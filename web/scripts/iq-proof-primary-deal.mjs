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

const unproved = "The sealed run could not be verified.";
const missingScore =
  /No Credit Score: the run has no credit scorecard\.|The scorecard is not available\./u;

function withheld(data) {
  assert.equal(data.deal_hold, hold);
  assert.ok(!data.trust_strip && !data.tranche_proposals);
  const body = JSON.stringify(data);
  assert.doesNotMatch(body, leak);
  assert.doesNotMatch(body, missingScore);
  if (data.kpis) {
    const card = data.kpis.creditScore;
    assert.equal(card.value, null);
    assert.equal(data.sources.traceById[card.traceId].reason, hold);
    const score = data.recommendations.creditScore;
    assert.equal(score.score, null);
    assert.equal(score.mean, null);
    assert.equal(score.scoredCount, 0);
    const entries = data.sources.register.filter(
      (entry) =>
        entry.block === "Credit Score" &&
        entry.row === "Credit Score" &&
        entry.column === "Value",
    );
    assert.equal(entries.length, 1);
    assert.equal(entries[0].kind, "gap");
    assert.equal(entries[0].written, hold);
    for (const trace of Object.values(data.sources.traceById)) {
      for (const operand of trace.operands) {
        if (operand.label === "Credit Score") assert.equal(operand.value, null);
      }
    }
  }
}

function shown(data, folder) {
  assert.equal(data.deal_hold, undefined);
  const strip = data.trust_strip;
  assert.ok(strip);
  assert.equal(data.tranche_proposals.length, 1);
  const proposal = data.tranche_proposals[0];
  const score = proposal.credit_score;
  const value = proposal.valuation;
  assert.equal(proposal.uncapped_call, "Hold");
  assert.equal(value.valuation_band, "Fair");
  assert.equal(score.total_factors, 17);
  if (folder === "e") {
    assert.equal(score.status, "Full");
    assert.equal(score.scored_count, 12);
    assert.equal(value.spread_diff_bps, "20");
    assert.ok(!proposal.provisional && !value.indicative_badge && !proposal.indicative_badge);
    return;
  }
  assert.equal(strip.evidence.band, "Preliminary");
  assert.equal(strip.evidence.core_present, 4);
  assert.equal(strip.evidence.core_due, 4);
  assert.equal(strip.evidence.supp_present, 0);
  assert.equal(strip.evidence.supp_due, 4);
  assert.equal(strip.grounding.band, "Weak");
  assert.equal(strip.grounding.verified_assessable, 0);
  assert.equal(strip.grounding.assessable, 239);
  assert.equal(strip.readiness.band, "Not Decidable");
  assert.equal(strip.readiness.conditional_count, 2);
  assert.equal(proposal.instrument_id, "Alder tranche A");
  assert.equal(score.status, "Provisional");
  assert.equal(score.scored_count, 9);
  assert.equal(score.composite_score, "3.00");
  assert.equal(value.peer_issuer_count, 5);
  assert.equal(value.indicative_badge, "Indicative (Talk)");
  assert.equal(Number(value.spread_diff_bps).toFixed(6), "1.666667");
  assert.equal(Number(value.wide_diff_bps).toFixed(6), "43.333333");
  assert.equal(value.wide_band, "Cheap");
}

function refused(body) {
  assert.doesNotMatch(body, leak);
  assert.doesNotMatch(
    body,
    /trust_strip|tranche_proposals|trust_inputs|valuation_inputs|creditScore|credit_score/u,
  );
}

async function checkReplies(context, base, folder, override = "", released = false) {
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
    if (extra && !reply.ok()) {
      refused(body);
      continue;
    }
    assert.equal(reply.status(), 200);
    let data;
    if (route.startsWith(snapshot)) {
      const pattern = /id="credit-snapshot-data" type="application\/json">(.*?)<\/script>/u;
      const block = body.match(pattern);
      data = JSON.parse(block[1]);
    } else {
      if (!released) assert.doesNotMatch(body, leak);
      if (route === "/connected/reports") continue;
      const rows = Object.values(JSON.parse(body).workspace.runs);
      data = rows.find((row) => row.folder === folder);
    }
    if (released) shown(data, folder);
    else withheld(data);
  }
}

async function checkScore(page, reason) {
  const score = page.getByTestId("kpi-creditScore");
  await score.waitFor();
  assert.equal(await score.innerText(), "–");
  await page.getByRole("button", { name: "Trace Credit score (gap)" }).click();
  const drawer = page.getByRole("dialog", { name: "Trace" });
  await drawer.getByText(reason, { exact: true }).waitFor();
  assert.doesNotMatch(await page.locator("body").innerText(), missingScore);
}

async function draw(context, base, folder, shown, query = "") {
  const page = await context.newPage();
  for (const route of [
    `/report/${folder}${query}#overview`,
    `/connected/deliverables/${folder}/credit-snapshot.html${query}`,
  ]) {
    const reply = await page.goto(base + route);
    if (query && !reply.ok()) {
      refused(await reply.text());
      continue;
    }
    assert.equal(reply.status(), 200);
    const text = (value) => page.getByText(value, { exact: true });
    const list = page.getByRole("list", { name: "Tranche proposals" });
    const overview = route.startsWith("/report");
    if (shown === "control") {
      const restricted = folder === "hold";
      const strip = page.getByRole("group", { name: "Trust strip" });
      if (restricted) {
        await text("Evidence · Preliminary").waitFor();
        assert.equal(await list.count(), 0);
        if (overview) {
          const preference = page.getByText("Instrument preference", { exact: true });
          await preference
            .locator("..")
            .getByText(/Withheld: The owner restricted/u)
            .waitFor();
        }
      } else {
        await list.getByText("Alder tranche A").waitFor();
        await list.getByText("Proposed call", { exact: true }).waitFor();
        await list.getByText("Hold", { exact: true }).waitFor();
        assert.equal(await list.getByText(/Indicative|Provisional|withheld/u).count(), 0);
      }
      if (restricted || folder.endsWith("sec")) {
        await text(restricted ? "Evidence · Preliminary" : "Evidence · Sparse").waitFor();
        await text("Grounding · Weak").waitFor();
        await text("Readiness · Not Decidable").click();
        await strip.getByText("Conditional · Executed credit agreement pending").waitFor();
        if (restricted) {
          await strip.getByText("Conditional · Final pricing pending").waitFor();
        }
        const counts = restricted ? "4/4 · Supporting 0/4" : "1/4 · Supporting 0/3";
        await text(`Core documents ${counts}`).waitFor();
      } else if (overview) {
        const confidence = page.getByRole("region", { name: "Confidence" });
        await confidence.getByText("Legacy Archive").waitFor();
        assert.equal(await strip.count(), 0);
      } else {
        assert.equal(await text("Assessment confidence").count(), 0);
      }
      assert.equal(await text(hold).count(), 0);
      assert.equal(await text(unproved).count(), 0);
    } else if (shown === true) {
      await list.getByText("Alder tranche A").waitFor();
      await list.getByText("Proposed call", { exact: true }).waitFor();
      await list.getByText("Hold", { exact: true }).waitFor();
      await list.getByText("Provisional credit score · 3.00").waitFor();
      await list.getByText("Indicative (Talk)").waitFor();
      await text("Evidence · Preliminary").waitFor();
      await text("Core documents 4/4 · Supporting 0/4").waitFor();
      assert.equal(await text(hold).count(), 0);
    } else {
      const reason = shown ? unproved : hold;
      await text(reason).waitFor();
      assert.equal(await list.count(), 0);
      assert.equal(await page.getByRole("group", { name: "Trust strip" }).count(), 0);
      assert.equal(await text("Legacy Archive").count(), 0);
      assert.equal(await text("Proposed call").count(), 0);
      assert.doesNotMatch(await page.locator("body").innerText(), leak);
      if (!overview) await checkScore(page, reason);
      if (shown === "row") break;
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
  const preview = server(["web/scripts/iq-proof-primary-deal-seed.py", "--preview", urls.preview]);
  urls.preview = await preview.read();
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
    for (const [name, base] of Object.entries(urls)) {
      if (/^(?:legacy-|stored-|fallback-|bad_digest-)/u.test(name)) {
        await draw(clean, base, "p", "row");
      } else if (name.startsWith("altered-") || name === "context") {
        await draw(clean, base, "p", "unproved");
      }
    }
    for (const name of ["PUB", "public-claim"]) {
      await checkReplies(clean, urls[name], "pub");
      await draw(clean, urls[name], "pub", false);
    }
    await draw(clean, urls.OPEN, "open", state === "on");
  }
  await draw(clean, urls.HOLD, "hold", "control");
  await checkReplies(clean, urls.preview, "p");
  await draw(clean, urls.preview, "p", false);
  await checkReplies(clean, urls.P, "p", "", true);
  await checkReplies(clean, urls.E, "e", "", true);
  await draw(clean, urls.P, "p", true);
  guard.assertOffline();
} finally {
  for (const child of children) child.kill("SIGINT");
  await browser.close();
  await proxy.close();
  await rm(workspace, { recursive: true, force: true });
}
