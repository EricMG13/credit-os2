import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { cp, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createOfflineProxy, installOfflineGuard } from "./offline-network.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const python = path.join(project, ".venv", "bin", "python");
const workspace = await mkdtemp(path.join(tmpdir(), "primary-"));
const hold = "Deal fields for new-issue runs are not released yet.";
const leak = /1\.6666|43\.3333|Indicative \(Talk\)/u;
const children = [];

function server(args) {
  const env = {
    PATH: process.env.PATH,
    PYTHONPATH: [project, path.join(project, "src"), path.join(project, "tests")].join(
      path.delimiter,
    ),
  };
  const child = spawn(python, args, { cwd: project, env, stdio: ["pipe", "pipe", "inherit"] });
  children.push(child);
  const lines = createInterface({ input: child.stdout });
  const read = async () => (await once(lines, "line", { signal: AbortSignal.timeout(180000) }))[0];
  return { child, read };
}

function withheld(data) {
  assert.equal(data.deal_hold, hold);
  assert.ok(!data.trust_strip && !data.tranche_proposals);
  assert.doesNotMatch(JSON.stringify(data), leak);
}

async function checkReplies(context, base, folder, override = "") {
  const snapshot = `/connected/deliverables/${folder}/credit-snapshot.html`;
  for (const route of [
    "/connected/library",
    "/connected/reports",
    "/connected/snapshot",
    `/connected/snapshot?run=${folder}`,
    snapshot,
    `${snapshot}?download=1`,
  ]) {
    const extra = override && route.includes("?") ? "&release=true" : override;
    const reply = await context.request.get(base + route + extra);
    const body = await reply.text();
    if (route.startsWith(snapshot)) {
      if (extra && !reply.ok()) {
        assert.doesNotMatch(body, leak);
        continue;
      }
      assert.equal(reply.status(), 200);
      const pattern = /id="credit-snapshot-data" type="application\/json">(.*?)<\/script>/u;
      const block = body.match(pattern);
      withheld(JSON.parse(block[1]));
    } else {
      assert.doesNotMatch(body, leak);
      if (extra && !reply.ok()) continue;
      assert.equal(reply.status(), 200);
      if (route !== "/connected/reports") {
        const rows = Object.values(JSON.parse(body).workspace.runs);
        withheld(rows.find((row) => row.folder === folder));
      }
    }
  }
}

async function draw(context, base, folder, shown, query = "") {
  const page = await context.newPage();
  for (const route of [
    `/report/${folder}${query}#overview`,
    `/connected/deliverables/${folder}/credit-snapshot.html${query}`,
  ]) {
    const reply = await page.goto(base + route);
    if (query && !reply.ok()) {
      assert.doesNotMatch(await reply.text(), leak);
      continue;
    }
    assert.equal(reply.status(), 200);
    const text = (value) => page.getByText(value, { exact: true });
    const list = page.getByRole("list", { name: "Tranche proposals" });
    if (shown === "control") {
      if (folder === "hold") {
        await text("Evidence · Preliminary").waitFor();
        assert.equal(await list.count(), 0);
        if (route.startsWith("/report")) await page.getByText(/owner restricted/u).waitFor();
      } else {
        await list.getByText("Alder tranche A").waitFor();
        await list.getByText("Hold", { exact: true }).waitFor();
        assert.equal(await list.getByText(/Indicative|Provisional|withheld/u).count(), 0);
        if (folder.endsWith("sec")) {
          await text("Evidence · Sparse").waitFor();
          await text("Grounding · Weak").waitFor();
          await text("Readiness · Not Decidable").click();
          await page
            .getByText(/Executed credit agreement pending/u)
            .first()
            .waitFor();
          await text("Core documents 1/4 · Supporting 0/3").waitFor();
        } else if (route.startsWith("/report")) {
          await text("Legacy Archive").waitFor();
        } else {
          assert.equal(await text("Assessment confidence").count(), 0);
        }
      }
      assert.equal(await text(hold).count(), 0);
    } else if (shown === true) {
      await list.getByText("Alder tranche A").waitFor();
      await list.getByText("Hold", { exact: true }).waitFor();
      await list.getByText("Provisional credit score · 3.00").waitFor();
      await list.getByText("Indicative (Talk)").waitFor();
      await text("Evidence · Preliminary").waitFor();
      await text("Core documents 4/4 · Supporting 0/4").waitFor();
      assert.equal(await text(hold).count(), 0);
    } else {
      const reason = shown === "unproved" ? "The sealed run could not be verified." : hold;
      await text(reason).waitFor();
      assert.equal(await list.count(), 0);
      assert.equal(await page.getByRole("group", { name: "Trust strip" }).count(), 0);
      assert.equal(await text("Legacy Archive").count(), 0);
      assert.equal(await text("Proposed call").count(), 0);
      assert.doesNotMatch(await page.locator("body").innerText(), leak);
      if (shown === "unproved") break;
    }
  }
  await page.close();
}

const proxy = await createOfflineProxy();
const browser = await chromium.launch({ proxy: proxy.settings });
const clean = await browser.newContext({ serviceWorkers: "block" });
const guard = await installOfflineGuard(clean);
try {
  const proof = server(["web/scripts/iq-proof-primary-deal-seed.py", workspace]);
  const urls = JSON.parse(await proof.read());
  const root = path.join(workspace, "ordinary");
  await cp(path.join(workspace, "P", "root"), root, { recursive: true });
  const normal = server(["-m", "react_frontend", "--root", root, "--port", "0"]);
  const live = (await normal.read()).replace(/\/$/u, "");
  for (const [base, folder] of [
    [urls.P, "p"],
    [urls.E, "e"],
    [urls.N2, "n2"],
    [urls.preview, "p"],
    [live, "p"],
  ]) {
    await checkReplies(clean, base, folder);
    await draw(clean, base, folder, false);
  }
  for (const override of ["query", "header", "cookie", "storage", "page"]) {
    const ctx = await browser.newContext({ serviceWorkers: "block" });
    const offline = await installOfflineGuard(ctx);
    if (override === "header") await ctx.setExtraHTTPHeaders({ "X-Release": "true" });
    if (override === "cookie") {
      await ctx.addCookies([{ url: urls.P, name: "release", value: "true" }]);
    }
    if (override === "storage") {
      await ctx.addInitScript(() => localStorage.setItem("release", "true"));
    }
    if (override === "page") {
      await ctx.addInitScript(() => {
        window.release = true;
      });
    }
    const query = override === "query" ? "?release=true" : "";
    await checkReplies(ctx, urls.P, "p", query);
    await draw(ctx, urls.P, "p", false, query);
    offline.assertOffline();
    await ctx.close();
  }
  for (const state of ["off", "on"]) {
    if (state === "on") {
      proof.child.stdin.write("1");
      assert.equal(await proof.read(), "ready");
    }
    for (const name of ["SEC", "PUBLIC_SEC", "RES", "EARN"]) {
      await draw(clean, urls[name], name.toLowerCase(), "control");
    }
    for (const name of ["stored", "fallback", "bad_digest", "altered"]) {
      await draw(clean, urls[name], "p", "unproved");
    }
    await draw(clean, urls.OPEN, "open", state === "on");
  }
  await draw(clean, urls.HOLD, "hold", "control");
  await draw(clean, urls.P, "p", true);
  await checkReplies(clean, urls.PUB, "pub");
  await draw(clean, urls.PUB, "pub", false);
  guard.assertOffline();
} finally {
  for (const child of children) child.kill("SIGINT");
  await browser.close();
  await proxy.close();
  await rm(workspace, { recursive: true, force: true });
}
