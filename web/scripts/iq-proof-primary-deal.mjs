import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { cp, mkdtemp, readFile, rm } from "node:fs/promises";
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
const liveClaim =
  /^(?:live(?: (?:run|provider))?|real(?: run)?|model provider|proved on an issuer)$/iu;
const missingScore =
  /No Credit Score: the run has no credit scorecard\.|The scorecard is not available\./u;

function withheld(data) {
  assert.equal(data.deal_hold, hold);
  assert.ok(!data.trust_strip && !data.tranche_proposals);
  assert.ok(!data.trust_inputs && !data.valuation_inputs);
  const body = JSON.stringify(data);
  assert.doesNotMatch(body, leak);
  assert.doesNotMatch(body, missingScore);
  assert.ok(!body.includes(noScore));
  if (data.kpis) {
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
    assert.equal(gap.reason, hold);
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
        entry.block === "Credit Score" && entry.row === "Credit Score" && entry.column === "Value",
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
    if (route.startsWith(snapshot)) assert.ok(data.kpis);
    else assert.ok(data && !data.kpis);
    if (typeof released === "function") released(data);
    else if (released) shown(data, folder);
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
    if (typeof shown === "function") {
      await shown(page, overview);
    } else if (shown === "control") {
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
          assert.equal(await text("Tranche proposals").count(), 0);
        } else {
          const section = page.getByRole("region", { name: "Tranche proposals" });
          const reason =
            "The owner restricted this output and field-specific clearance is unavailable.";
          await section.getByText(reason, { exact: true }).waitFor();
        }
        assert.equal(await page.getByText(/The owner restricted/u).count(), 1);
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
      assert.equal(await text(noScore).count(), 0);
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

async function checkOverrides(base, folder) {
  for (const override of ["query", "header", "cookie", "storage", "page"]) {
    const ctx = await browser.newContext({ serviceWorkers: "block" });
    const offline = await installOfflineGuard(ctx);
    if (override === "header") await ctx.setExtraHTTPHeaders({ "X-Release": "true" });
    if (override === "cookie") {
      await ctx.addCookies([{ url: base, name: "release", value: "true" }]);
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
    await checkReplies(ctx, base, folder, query);
    await draw(ctx, base, folder, false, query);
    offline.assertOffline();
    await ctx.close();
  }
}

const frozen = path.join(project, "proof", "syn-k3");
const noScore = "This run has no credit scorecard, so no score or call is given.";
const noSpread =
  "Valuation withheld: No usable price talk or spread was supplied for this tranche.";
const missing = [
  "Price talk",
  "Management model / financial projections",
  "Rating agency presale / credit opinion",
  "Current peer RV book",
  "Historical quarterly/interim bridge",
];

async function submitCase(name) {
  const service = server(["web/scripts/iq-proof-primary-deal-seed.py", "--k3", workspace, name]);
  const base = (await service.read()).replace(/\/$/u, "");
  const headers = { Origin: base };
  const post = async (route, data) => {
    const reply = await clean.request.post(base + route, { headers, data });
    const body = await reply.json();
    assert.equal(reply.status(), 200, JSON.stringify(body));
    return body;
  };
  const { id } = await post("/api/submissions");
  const route = `/api/submissions/${id}`;
  const files = {
    P: ["01", "02", "03", "04"],
    C: ["01", "02", "03", "04"],
    W: ["01", "02", "03", "04"],
    N: ["01", "02", "03"],
    E: ["02", "11", "12", "13"],
    N2: ["01", "02", "03", "04"],
  };
  const market = { E: "15", N: "05-no-talk" }[name] ?? "05";
  const upload = async (source, target) => {
    const bytes = await readFile(path.join(frozen, `SYN-K3-${source}`));
    const result = await post(`${route}/files?name=${target}`, bytes);
    assert.equal(result.name, target);
  };
  for (const number of files[name]) {
    await upload(`${number}.txt`, `SYN-K3-${number}.txt`);
  }
  await upload(market, "valuation-market.json");
  const stage = name === "E" ? "E" : "P";
  const context = JSON.parse(await readFile(path.join(frozen, `context-K3-${stage}.json`), "utf8"));
  const modules =
    name === "N2" ? ["CP-1A", "CP-4", "CP-4B", "CP-5"] : ["CP-2", "CP-3", "CP-4", "CP-4B", "CP-5"];
  const answers = {
    context,
    modules,
    level: "advanced",
    model: "gpt",
    effort: "fast",
    max_turns: 2,
    submitted_by: "Proof A",
  };
  const summary = await post(`${route}/summary`, answers);
  assert.equal(summary.error, "");
  assert.equal(summary.synthetic_blocker, undefined);
  assert.equal(summary.prior_choice, "none");
  assert.ok(summary.digest);
  const { run: folder } = await post(`${route}/submit`, { answers, digest: summary.digest });
  const deadline = Date.now() + 150000;
  while (Date.now() < deadline) {
    const reply = await clean.request.get(`${base}/connected/activity/${folder}`);
    assert.equal(reply.status(), 200);
    const { status, reason } = await reply.json();
    if (status === "finished") {
      const published = await clean.request.get(`${base}/connected/snapshot?run=${folder}`);
      assert.equal(published.status(), 200);
      const rows = Object.values((await published.json()).workspace.runs);
      assert.ok(rows.some((row) => row.folder === folder && row.publicationVerified));
      return { name, base, folder, service };
    }
    assert.ok(["running", "queued"].includes(status), reason);
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  assert.fail(`K3-${name} did not finish`);
}

// V4-K3-01, 04–16 and C6-3. Server on, S1 and S3 including the download.
function readK3(data, name, sealed, names) {
  // The Snapshot replaces module codes in text with reader names.
  const projection = data.kpis
    ? JSON.parse(JSON.stringify(sealed), (_, value) =>
        typeof value === "string"
          ? value.replace(/CP-[0-9]+[A-Z]?/gu, (code) => names[code])
          : value,
      )
    : sealed;
  for (const field of ["deal_hold", "trust_strip", "tranche_proposals"]) {
    assert.deepEqual(data[field], projection[field]);
  }
  if (data.kpis) {
    assert.equal(data.meta.runKind, "Synthetic test");
  } else {
    assert.equal(data.publicationVerified, true);
  }
  const evidence = data.trust_strip.evidence;
  if (name === "P") {
    assert.equal(evidence.band, "Preliminary");
    assert.deepEqual(
      [evidence.core_present, evidence.core_due, evidence.supp_present, evidence.supp_due],
      [4, 4, 0, 4],
    );
  }
  if (name === "N2") {
    assert.equal(data.deal_hold, noScore);
    assert.equal(data.tranche_proposals, undefined);
    if (data.kpis) {
      assert.equal(data.kpis.creditScore.display, "–");
      assert.equal(data.kpis.creditScore.value, null);
      assert.equal(data.recommendations.creditScore.score, null);
      assert.equal(data.recommendations.creditScore.mean, null);
    }
    return;
  }
  assert.equal(data.deal_hold, undefined);
  assert.equal(data.tranche_proposals.length, 1);
  const [row] = data.tranche_proposals;
  assert.equal(row.instrument_id, "Alder tranche A");
  const { credit_score: score, valuation } = row;
  const expected = {
    P: ["Provisional", 9, "3.00", "Hold"],
    C: ["Provisional", 8, "3.00", "Hold"],
    W: ["Not Scored", 7, null, "Withheld"],
    E: ["Full", 12, "3.00", "Hold"],
    N: ["Provisional", 9, "3.00", "Withheld"],
  };
  assert.deepEqual(
    [score.status, score.scored_count, score.composite_score, row.uncapped_call],
    expected[name],
  );
  assert.equal(score.total_factors, 17);
  assert.equal(row.provisional, ["P", "C", "N"].includes(name));
  assert.equal(row.mandate_adjusted_call, null);
  if (name === "C") {
    assert.deepEqual(score.missing_core_factors, ["Maturity profile"]);
    assert.equal(score.liquidity_scored, true);
    assert.equal(score.maturity_scored, false);
  }
  if (name === "N") {
    assert.deepEqual([evidence.core_present, evidence.core_due], [3, 4]);
    assert.deepEqual(evidence.missing_due, missing);
    assert.equal(valuation.valuation_band, "Withheld");
    assert.equal(valuation.withheld_reason, "Missing Spread");
    assert.equal(valuation.spread_diff_bps, null);
    assert.equal(valuation.wide_diff_bps, null);
    assert.equal(valuation.wide_band, null);
    return;
  }
  assert.equal(valuation.withheld_reason, null);
  if (name === "E") {
    assert.equal(valuation.indicative_badge, null);
    assert.equal(row.indicative_badge, null);
    assert.equal(valuation.valuation_band, "Fair");
    assert.equal(valuation.spread_diff_bps, "20");
  } else {
    assert.equal(valuation.indicative_badge, "Indicative (Talk)");
    assert.equal(row.indicative_badge, "Indicative (Talk)");
    assert.equal(valuation.valuation_band, "Fair");
    assert.equal(valuation.wide_band, "Cheap");
    assert.equal(Number(valuation.spread_diff_bps).toFixed(6), "1.666667");
    assert.equal(Number(valuation.wide_diff_bps).toFixed(6), "43.333333");
  }
  if (name === "W" && data.kpis) {
    assert.equal(data.kpis.creditScore.display, "–");
    assert.equal(data.kpis.creditScore.value, null);
    assert.equal(data.recommendations.creditScore.score, null);
    assert.equal(data.recommendations.creditScore.mean, null);
  }
}

// V4-K3-01, 04–17 and C6-3. Server on, S2 and S4.
async function drawK3(page, overview, name) {
  const text = (value) => page.getByText(value, { exact: true });
  const list = page.getByRole("list", { name: "Tranche proposals" });
  const strip = page.getByRole("group", { name: "Trust strip" });
  await strip.waitFor();
  if (overview) {
    const mode = page.locator('meta[name="credit-os-mode"]');
    assert.equal(await mode.getAttribute("content"), "synthetic");
    const facts = page.getByRole("list", { name: "Run facts" });
    await facts.getByText("Synthetic test", { exact: true }).waitFor();
    for (const item of await facts.getByRole("listitem").allTextContents()) {
      assert.doesNotMatch(item.trim(), liveClaim);
    }
  } else {
    const header = page.locator("header").getByText("Synthetic test");
    await header.waitFor();
    const parts = (await header.innerText()).split(" · ");
    assert.ok(parts.includes("Synthetic test"));
    for (const part of parts) assert.doesNotMatch(part.trim(), liveClaim);
  }
  assert.equal(await text(hold).count(), 0);
  if (name === "N2") {
    await text("Tranche proposals").waitFor();
    await text(noScore).waitFor();
    assert.equal(await text(noScore).count(), 1);
    assert.equal(await list.count(), 0);
    assert.equal(await text("Proposed call").count(), 0);
    if (!overview) await checkScore(page, noScore);
    return;
  }
  const row = list.getByRole("listitem");
  const label = (value) => row.getByText(value, { exact: true }).waitFor();
  await label("Alder tranche A");
  await label("Proposed call");
  const call = ["W", "N"].includes(name) ? "Withheld" : "Hold";
  await label(call);
  assert.deepEqual(await row.locator("dd").allTextContents(), [call]);
  const counts = {
    P: "Provisional · 9 of 17 factors scored",
    C: "Provisional · 8 of 17 factors scored",
    W: "Not Scored · 7 of 17 factors scored",
    E: "Full · 12 of 17 factors scored",
    N: "Provisional · 9 of 17 factors scored",
  };
  await label(counts[name]);
  assert.equal(await text(noScore).count(), 0);
  if (name === "P") {
    await text("Evidence · Preliminary").waitFor();
    await text("Core documents 4/4 · Supporting 0/4").waitFor();
  }
  if (name === "C") {
    await label("Unscored core factors: Maturity profile");
    assert.doesNotMatch(await row.innerText(), /Full|Not Scored/u);
  }
  if (name === "W") {
    await label("A provisional score needs at least 8 scored factors.");
    assert.deepEqual(await row.locator("p").allTextContents(), [
      "Not Scored · 7 of 17 factors scored",
      "A provisional score needs at least 8 scored factors.",
    ]);
    assert.doesNotMatch(await row.innerText(), /3\.00|Provisional/u);
  } else if (name === "E") {
    assert.doesNotMatch(await row.innerText(), /Provisional|Indicative/u);
    const count = row.getByText(counts.E, { exact: true });
    assert.equal(await count.locator("..").innerText(), "Full · 12 of 17 factors scored · 3.00");
  } else {
    await label("Provisional credit score · 3.00");
  }
  if (name === "N") {
    assert.deepEqual(await row.locator("p").allTextContents(), [counts.N, noSpread]);
    await text("Core documents 3/4 · Supporting 0/4").waitFor();
    await text(`Missing documents · ${missing.join(", ")}`).waitFor();
    assert.equal(await row.getByText("Hold", { exact: true }).count(), 0);
    assert.doesNotMatch(await row.innerText(), /Fair|Cheap|Rich|Indicative/u);
  } else {
    assert.equal(await row.getByText(noSpread, { exact: true }).count(), 0);
    if (name !== "E") await label("Indicative (Talk)");
  }
}

async function proveK3({ name, base, folder, service }) {
  // V4-K3-18 and C6-1/2, default off. Reuse the clean context for C6-3.
  await checkReplies(clean, base, folder);
  await draw(clean, base, folder, false);
  if (name === "P") await checkOverrides(base, folder);
  service.child.stdin.write(`${folder}\n`);
  const { sealed, names } = JSON.parse(await service.read());
  await checkReplies(clean, base, folder, "", (data) => readK3(data, name, sealed, names));
  await draw(clean, base, folder, (page, overview) => drawK3(page, overview, name));
}

const proxy = await createOfflineProxy();
const browser = await chromium.launch({ proxy: proxy.settings });
const clean = await browser.newContext({ serviceWorkers: "block" });
const guard = await installOfflineGuard(clean);
try {
  const cases = ["P", "C", "W", "E", "N", "N2"];
  const runs = await Promise.all(cases.map(submitCase));
  await Promise.all(runs.map(proveK3));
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
  await checkOverrides(urls.P, "p");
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
