// Standalone Credit Snapshot HTML proof against real Chromium/Edge over file:// (no server).
// Run via: npm --prefix web run proof:snapshot -- [--out ../proof-artifacts/snapshot]

import { execFileSync } from "node:child_process";
import { access, mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { chromium } from "playwright";
import { proofBrowsers } from "./proof-browsers.mjs";

const REPO_ROOT = path.resolve(import.meta.dirname, "../..");
const WEB_ROOT = path.resolve(import.meta.dirname, "..");
const ACCEPTANCE_PATH = path.join(
  REPO_ROOT,
  "tests/fixtures/credit_snapshot/ics10_acceptance.json",
);
const INTERACTIVE_SEL =
  "main button, main input, main textarea, main select, main [data-trace-id], " +
  'main [role="button"], main [role="grid"], main [role="gridcell"]';
const TAB_SHOTS = ["tab1", "tab2-model", "tab3-matrix", "tab4-sources"];
// The caption required by ICS-10, independent of the Snapshot's rendering code.
const READER_EDITS_CAPTION = "Contains analyst edits layered over the immutable run baseline.";

const PY_RENDER_SCRIPT = [
  "import json, sys; from pathlib import Path; import credit_snapshot_case as cs",
  "from deploy_workflow import credit_snapshot as snap, credit_snapshot_html as html_mod",
  "from deploy_workflow import credit_snapshot_payload as payload_mod",
  "out_dir, assets_dir, public_dir = (Path(a) for a in sys.argv[1:4])",
  "meta, tdg = {}, cs.RETAINED_TDG_CASE",
  'for fn, c in [("synthetic-full.html", cs.CASES["full"]), ("retained-tdg.html", tdg)]:',
  '    b = cs.build_case(out_dir / "_work" / c.name, c)',
  "    pl = payload_mod.build_payload(snap.gather(snap.load_run(b.folder, b.stores.both())))",
  "    html = html_mod.render_html(pl, assets_dir=assets_dir, public_dir=public_dir)",
  '    (out_dir / fn).write_text(html, "utf-8")',
  '    cap, br = pl["capitalStructure"], pl["ebitdaBridge"]',
  '    meta[fn] = [len(pl["sources"]["register"]), len(cap["instruments"]),',
  '                cap["totalDebt"], br["reported"], br["structuringEbitda"]]',
  "print(json.dumps(meta))",
].join("\n");

const assert = (cond, msg) => {
  if (!cond) throw new Error(msg);
};
const escapeRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const region = (page, name) => page.getByRole("region", { name });
const box = (root, name) => root.getByRole("textbox", { name });
const boxVal = (root, name) => box(root, name).inputValue();
const shot = (page, dir, name) => page.screenshot({ path: path.join(dir, name), fullPage: true });
const waitNoControls = (page) =>
  page.waitForFunction((s) => document.querySelectorAll(s).length === 0, INTERACTIVE_SEL);
const waitEditInputs = (page) =>
  page.waitForFunction(() => document.querySelectorAll("main input").length > 0);
const waitPaint = (page) =>
  page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

function parseOutDir(argv) {
  const idx = argv.indexOf("--out");
  if (idx === -1) return path.join(REPO_ROOT, "proof-artifacts/snapshot");
  const val = argv[idx + 1];
  assert(val && !val.startsWith("--"), "--out requires a directory argument");
  return path.resolve(process.cwd(), val);
}

function buildHtmlCases(workDir, assetsDir, publicDir) {
  const args = ["run", "--no-sync", "python", "-", workDir, assetsDir, publicDir];
  const stdout = execFileSync("uv", args, {
    input: PY_RENDER_SCRIPT,
    cwd: REPO_ROOT,
    env: { ...process.env, PYTHONPATH: path.join(REPO_ROOT, "tests") },
    timeout: 120_000,
    encoding: "utf8",
    stdio: ["pipe", "pipe", "inherit"],
  });
  return JSON.parse(stdout.trim());
}

async function openStandalonePage(context, htmlPath, expectedIssuer) {
  const page = await context.newPage();
  const runtime = { consoleErrors: 0, failures: [] };
  const fail = (msg) => runtime.failures.push(msg);
  await page.addInitScript(() => {
    window.__cspErrors = [];
    const onSpv = (e) => window.__cspErrors.push(`${e.violatedDirective}:${e.blockedURI}`);
    window.addEventListener("securitypolicyviolation", onSpv);
  });
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (/^(file|data|blob):/i.test(url)) return route.fallback();
    fail(`blocked non-local request: ${url}`);
    return route.abort("blockedbyclient");
  });
  await page.routeWebSocket("**/*", (ws) => {
    fail(`ws: ${ws.url()}`);
    ws.close();
  });
  page.on("console", (msg) => {
    if (msg.type() !== "error") return;
    runtime.consoleErrors += 1;
    fail(`console error: ${msg.text()}`);
  });
  page.on("pageerror", (err) => fail(`pageerror: ${String(err)}`));
  page.on("requestfailed", (r) => !r.url().startsWith("blob:") && fail(`req: ${r.url()}`));
  await page.goto(pathToFileURL(htmlPath).href, { waitUntil: "load" });
  await page.getByRole("heading", { level: 1, name: expectedIssuer }).waitFor();
  return { page, runtime };
}

async function checkRuntimeClean(page, runtime, label, check) {
  const csp = await page.evaluate(() => window.__cspErrors ?? []);
  check(runtime.failures.length === 0, `${label}: ${runtime.failures.join("; ")}`);
  check(csp.length === 0, `${label} CSP errors: ${csp.join("; ")}`);
  return { consoleErrors: runtime.consoleErrors, cspErrors: csp.length };
}

async function setMode(page, modeLabel, check) {
  const grp = page.getByRole("group", { name: "View mode" });
  const btn = grp.getByRole("button", { name: modeLabel, exact: true });
  await btn.click();
  check((await btn.getAttribute("aria-pressed")) === "true", `Mode ${modeLabel} not active`);
}

async function clickTab(page, tabLabel) {
  const nav = page.getByRole("navigation", { name: "Report sections" });
  const link = nav.getByRole("link", { name: new RegExp(`^${escapeRe(tabLabel)}`) });
  await link.click();
  const active = link.and(page.locator('[aria-current="page"]'));
  await active.waitFor();
}

async function assertPositiveChartSvgs(page, label, check) {
  await waitPaint(page);
  const res = await page.evaluate(() => {
    const bad = (els) =>
      els.map((e) => e.getBoundingClientRect()).filter((r) => r.width <= 0 || r.height <= 0);
    const surfaces = [...document.querySelectorAll("main svg.recharts-surface")];
    const pies = [...document.querySelectorAll("main .recharts-pie")]
      .map((el) => el.closest("svg"))
      .filter(Boolean);
    return { count: surfaces.length, badSurfaces: bad(surfaces), badPies: bad(pies) };
  });
  check(res.count > 0, `${label}: expected rendered chart SVGs`);
  check(res.badSurfaces.length === 0, `${label}: bad SVGs ${JSON.stringify(res)}`);
  check(res.badPies.length === 0, `${label}: bad pie SVGs ${JSON.stringify(res)}`);
}

async function assertReaderMainPurity(page, acceptance, label, check) {
  check((await page.getByRole("list", { name: "Trace key" }).count()) === 0, `${label}: Trace key`);
  const controls = await page.locator(INTERACTIVE_SEL).count();
  check(controls === 0, `${label}: ${controls} controls inside <main>`);
  const leaks = await page.evaluate(
    ({ subs, stand }) => {
      const text = document.querySelector("main")?.innerText ?? "";
      const standSet = new Set(stand);
      const badLine = [];
      for (const raw of text.split("\n")) {
        if (standSet.has(raw.trim())) badLine.push(raw.trim());
      }
      return { badSub: subs.filter((s) => text.includes(s)), badLine };
    },
    { subs: acceptance.forbiddenMainSubstrings, stand: acceptance.forbiddenStandaloneLabels },
  );
  check(leaks.badSub.length === 0, `${label}: leaked ${leaks.badSub.join(", ")}`);
  check(leaks.badLine.length === 0, `${label}: leaked control ${leaks.badLine.join(", ")}`);
}

async function checkReaderBridgeGap(page, spec, check, view) {
  const gap = spec.ebitdaBridgeGap;
  if (!gap) return;
  const bridge = region(page, /^EBITDA bridge/);
  check(await bridge.getByText(gap.reader, { exact: true }).isVisible(), `${view}: bridge wording`);
  check(
    !(await bridge.innerText()).includes(gap.reason),
    `${view}: internal bridge reason visible`,
  );
}

async function checkAllTabsReaderPurity(page, ctx) {
  const { acceptance, spec, isSynth, snap, check } = ctx;
  await setMode(page, "Reader", check);
  for (let i = 0; i < acceptance.tabs.length; i += 1) {
    const tab = acceptance.tabs[i];
    await clickTab(page, tab);
    await assertReaderMainPurity(page, acceptance, `${spec.slug} Reader ${tab}`, check);
    const text = await page.locator("main").innerText();
    if (i === 0) {
      await checkReaderBridgeGap(page, spec, check, "Reader");
      check((await region(page, spec.a1.blankThesisHeading).count()) === 0, "Blank thesis shown");
      check(text.includes(spec.meta.liquidityDisplay), `${spec.slug}: missing liquidity`);
      await assertPositiveChartSvgs(page, `${spec.slug} Reader Tab 1`, check);
    } else if (i === 1) {
      const sel = 'main [class*="sticky"], main [class*="max-h-[70vh]"]';
      check((await page.locator(sel).count()) === 0, `${spec.slug}: Model sticky/max-h leaked`);
      check(text.includes(spec.a1.modelRevenueDisplay), `${spec.slug}: missing Model revenue`);
    } else if (i === 3) {
      if (spec.ebitdaBridgeGap) {
        const reason = region(page, "Run and limitations").getByText(spec.ebitdaBridgeGap.reason, {
          exact: true,
        });
        check(await reason.isVisible(), "Sources lost the exact EBITDA bridge gap reason");
      }
      for (const f of spec.sources.digestFiles) check(text.includes(f), `Missing digest ${f}`);
      if (spec.sources.limitation) check(text.includes(spec.sources.limitation), "Missing gap");
      const rows = await region(page, "Provenance register").locator("tbody tr").count();
      check(rows === spec.sources.expectedReaderRowsCap, `${spec.slug}: rows=${rows}`);
      const cap = `Showing first ${spec.sources.expectedReaderRowsCap} of `;
      check(text.includes(cap), "Missing Sources row cap caption");
    }
    if ((isSynth && i > 0) || (!isSynth && i === 3)) {
      await snap(`${ctx.prefix}-reader-${TAB_SHOTS[i]}-1440.png`);
    }
  }
  await clickTab(page, acceptance.tabs[0]);
}

async function checkEditBasicsAndCharts(page, spec, check) {
  await setMode(page, "Edit", check);
  check((await page.getByRole("list", { name: "Trace key" }).count()) === 1, "Trace key missing");
  const traces = page.locator('main button[aria-label^="Trace "]');
  check((await traces.count()) > 0, `${spec.slug}: no Trace buttons`);
  await traces.first().click();
  await page.getByRole("dialog", { name: "Trace" }).waitFor();
  await page.getByRole("button", { name: "Close" }).click();
  const mix = region(page, "Business and revenue mix");
  check((await mix.getByRole("button", { name: /^(More|Less)$/i }).count()) === 0, "More/Less");
  await assertPositiveChartSvgs(page, `${spec.slug} Edit Tab 1`, check);
}

async function verifyInstrumentNamesFit(page, ctx) {
  const { acceptance, spec, check } = ctx;
  const names = region(page, "Capital structure table").getByRole("textbox", {
    name: /^Instrument /,
  });
  check((await names.count()) > 0, `${spec.slug}: no instrument name controls`);
  for (const width of acceptance.viewports) {
    await page.setViewportSize({ width, height: 900 });
    await waitPaint(page);
    const clipped = await names.evaluateAll((fields) =>
      fields
        .filter((f) => f.scrollWidth > f.clientWidth + 1 || f.scrollHeight > f.clientHeight + 1)
        .map((f) => f.getAttribute("aria-label")),
    );
    check(clipped.length === 0, `${spec.slug} Edit @${width}: clipped ${clipped.join(", ")}`);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await waitPaint(page);
}

async function applyEditsAndVerify(page, ctx) {
  const { acceptance, spec, isSynth, check } = ctx;
  const { profileField: pf, capitalStructure: inst } = spec.a3;
  const fill = async (el, want, next, msg) => {
    check((await el.inputValue()) === want, msg);
    await el.fill(next);
  };
  await fill(box(region(page, pf.region), pf.label), pf.original, pf.edited, "Company baseline");

  const cap = region(page, /^Capital structure/);
  if (spec.instrumentCount !== undefined) {
    const n = await cap.getByRole("textbox", { name: /^Instrument / }).count();
    check(n === spec.instrumentCount, `Instrument count ${n} !== ${spec.instrumentCount}`);
  }
  const instBox = box(cap, inst.firstInstrumentLabel);
  await instBox.fill(`${inst.firstInstrumentOriginal} — senior secured notes, second tranche`);
  await verifyInstrumentNamesFit(page, ctx);
  await instBox.fill(inst.firstInstrumentEdited);
  const instRow = instBox.locator("xpath=ancestor::tr");
  const outCell = instRow.locator("td").nth(4);
  check((await outCell.locator("input").count()) === 0, "Outstanding must remain locked");
  check((await outCell.innerText()).includes(inst.lockedOutstanding), "Missing outstanding");
  const total = cap.locator("tr", { hasText: "Total debt" });
  check((await total.innerText()).includes(inst.lockedTotalDebtDisplay), "Total debt wrong");
  check((await total.locator("input").count()) === 0, "Total debt must remain locked");

  const snippets = [pf.edited, inst.firstInstrumentEdited];
  if (isSynth) {
    const { summaryField: sf, crossTabAssessment: mgmt, relativeValue: rv } = spec.a3;
    const m1 = box(region(page, mgmt.tab1Region), mgmt.label);
    await fill(m1, mgmt.original, mgmt.tab1Edited, "Management baseline mismatch");
    await clickTab(page, acceptance.tabs[2]);
    const m3 = box(region(page, mgmt.tab3Region), mgmt.label);
    await fill(m3, mgmt.tab1Edited, mgmt.tab3Edited, "Tab1->Tab3 sync failed");
    await clickTab(page, acceptance.tabs[0]);
    check((await m1.inputValue()) === mgmt.tab3Edited, "Tab3->Tab1 sync failed");

    const sum = box(region(page, sf.region), sf.label);
    check((await sum.inputValue()).startsWith(sf.originalPrefix), "Strength mismatch");
    await sum.fill(sf.edited);

    const rvReg = region(page, "Relative value");
    const bidBox = box(rvReg, `Bid ${rv.peerName}`);
    await bidBox.fill(rv.bidValue);
    await box(rvReg, `Ask ${rv.peerName}`).fill(rv.askValue);
    const peerTxt = await bidBox.locator("xpath=ancestor::tr").innerText();
    check(
      peerTxt.includes(rv.expectedMid) && peerTxt.includes("computed from analyst quotes"),
      `Mid: ${peerTxt}`,
    );
    snippets.push(sf.edited, mgmt.tab3Edited, rv.expectedMid, "computed from analyst quotes");
  }
  await page.getByRole("button", { name: spec.a3.expectedResetButtonLabel }).waitFor();
  await setMode(page, "Reader", check);
  await page.getByTestId("reader-edits-disclosure").waitFor();
  check((await page.locator(INTERACTIVE_SEL).count()) === 0, "Controls leaked after edits");
  const text = await page.locator("main").innerText();
  for (const snippet of snippets) check(text.includes(snippet), `Missing: ${snippet}`);
  await setMode(page, "Edit", check);
}

async function checkModelCell(page, modelEdit, check, msg) {
  const cell = page.locator(`[data-cell="${modelEdit.cellKey}"]`);
  check((await cell.getAttribute("data-overridden")) === "true", `${msg} override attr`);
  check((await cell.innerText()).trim() === modelEdit.expectedDisplay, `${msg} display`);
  const cls = (await cell.getAttribute("class")) ?? "";
  check(cls.includes("text-pastel-amber-ink"), `${msg} amber class`);
}

async function verifyPrintParity(page, ctx) {
  const { snap, prefix, spec, isSynth, check } = ctx;
  const checkOff = async (tag) => {
    await waitNoControls(page);
    await checkReaderBridgeGap(page, spec, check, tag);
    await assertPositiveChartSvgs(page, `${spec.slug} ${tag}`, check);
  };
  await page.emulateMedia({ media: "print" });
  await checkOff("@media print");
  if (isSynth) {
    const { peerName, expectedMid } = spec.a3.relativeValue;
    const peer = region(page, "Valuation peers").getByRole("row", {
      name: new RegExp(escapeRe(peerName)),
    });
    const displayed = await peer.innerText();
    check(
      displayed.includes(expectedMid) && displayed.includes("computed from analyst quotes"),
      `Print lost analyst Mid provenance: ${displayed}`,
    );
  }
  await snap(`${prefix}-print-tab1-1440.png`);
  await page.emulateMedia({ media: "screen" });
  await waitEditInputs(page);
  await page.evaluate(() => window.dispatchEvent(new Event("beforeprint")));
  await checkOff("beforeprint");
  await page.evaluate(() => window.dispatchEvent(new Event("afterprint")));
  await waitEditInputs(page);

  await page.evaluate((sel) => {
    window.__printCap = null;
    window.__origPrint = window.print;
    const ok = (e) => {
      const r = e.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    window.print = () => {
      const svgs = [...document.querySelectorAll("main svg.recharts-surface")];
      const controls = document.querySelectorAll(sel).length;
      window.__printCap = { controls, svgsOk: svgs.length > 0 && svgs.every(ok) };
    };
  }, INTERACTIVE_SEL);
  await page.getByRole("button", { name: "Print", exact: true }).click();
  await page.waitForFunction(() => window.__printCap !== null);
  const cap = await page.evaluate(() => {
    const out = window.__printCap;
    window.print = window.__origPrint;
    return out;
  });
  check(cap.controls === 0 && cap.svgsOk, `${spec.slug} print failed: ${JSON.stringify(cap)}`);
  await waitEditInputs(page);
}

async function verifySaveAndReopen(context, page, workDir, ctx) {
  const { acceptance, spec, isSynth, check } = ctx;
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /^Save HTML/ }).click(),
  ]);
  check(download.suggestedFilename().endsWith(".html"), "Saved download is not HTML");
  const savedPath = path.join(workDir, `${spec.slug}-saved.html`);
  await download.saveAs(savedPath);

  const { page: p2, runtime } = await openStandalonePage(context, savedPath, spec.meta.issuer);
  try {
    const grp = p2.getByRole("group", { name: "View mode" });
    const rdr = grp.getByRole("button", { name: "Reader", exact: true });
    check((await rdr.getAttribute("aria-pressed")) === "true", "Reopened default not Reader");
    await p2.getByTestId("reader-edits-disclosure").waitFor();
    const txt = await p2.locator("main").innerText();
    const { profileField: pf, capitalStructure: inst, expectedResetButtonLabel: rst } = spec.a3;
    const { summaryField: sf, crossTabAssessment: mgmt, relativeValue: rv, modelEdit } = spec.a3;
    const rdrWant = [pf.edited, inst.firstInstrumentEdited];
    if (isSynth) rdrWant.push(sf.edited, rv.expectedMid, "computed from analyst quotes");
    for (const s of rdrWant) check(txt.includes(s), `Reopened Reader missing: ${s}`);
    if (isSynth) {
      await clickTab(p2, acceptance.tabs[2]);
      check((await region(p2, mgmt.tab3Region).innerText()).includes(mgmt.tab3Edited), "Tab 3");
      await clickTab(p2, acceptance.tabs[1]);
      const main = p2.locator("main");
      const disclosure = main.getByTestId("reader-edits-disclosure");
      check((await disclosure.count()) === 1, "Reopened Model requires one global disclosure");
      check(await disclosure.isVisible(), "Reopened Model global disclosure is hidden");
      check(
        (await disclosure.innerText()) === READER_EDITS_CAPTION,
        "Reopened Model global disclosure wording changed",
      );
      check(
        (await main.getByText(READER_EDITS_CAPTION, { exact: true }).count()) === 1,
        "Reopened Model repeats the global disclosure text",
      );
      const formerNote = main.getByText(
        "Highlighted amber figures reflect analyst edits layered over the run baseline.",
        { exact: true },
      );
      check(
        (await main.getByTestId("model-reader-edits-note").count()) === 0 &&
          (await formerNote.count()) === 0,
        "Reopened Model repeats the analyst-edit disclosure in a separate note",
      );
      await checkModelCell(p2, modelEdit, check, "Reopened Reader Model");
      await clickTab(p2, acceptance.tabs[0]);
    }
    await setMode(p2, "Edit", check);
    const checkBox = async (reg, lbl, want) =>
      check((await boxVal(region(p2, reg), lbl)) === want, `Reopened ${lbl}`);
    await checkBox(pf.region, pf.label, pf.edited);
    await checkBox(/^Capital structure/, inst.firstInstrumentLabel, inst.firstInstrumentEdited);
    await p2.getByRole("button", { name: rst }).waitFor();
    if (isSynth) {
      await checkBox(sf.region, sf.label, sf.edited);
      await checkBox("Relative value", `Bid ${rv.peerName}`, rv.bidValue);
      await checkBox("Relative value", `Ask ${rv.peerName}`, rv.askValue);
      const rvReg = region(p2, "Relative value");
      const peerRow = box(rvReg, `Bid ${rv.peerName}`).locator("xpath=ancestor::tr");
      check((await peerRow.innerText()).includes(rv.expectedMid), "Reopened RV Mid mismatch");
      await clickTab(p2, acceptance.tabs[2]);
      await checkBox(mgmt.tab3Region, mgmt.label, mgmt.tab3Edited);
      await clickTab(p2, acceptance.tabs[1]);
      await p2.getByRole("button", { name: /^Reset all/ }).waitFor();
      await checkModelCell(p2, modelEdit, check, "Reopened Edit Model");
    }
    return await checkRuntimeClean(p2, runtime, `${spec.slug} reopened`, check);
  } finally {
    await p2.close();
  }
}

async function verifyResponsiveReader(page, ctx) {
  const { acceptance, isSynth, snap, prefix, spec, check } = ctx;
  await setMode(page, "Reader", check);
  const overflow = {};
  for (const width of acceptance.viewports) {
    await page.setViewportSize({ width, height: 900 });
    await waitPaint(page);
    const dims = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    const msg = `${spec.slug} @${width}: ${JSON.stringify(dims)}`;
    check(dims.scrollWidth <= dims.innerWidth + 1, msg);
    overflow[String(width)] = dims;
    if (isSynth || width === 1440) await snap(`${prefix}-reader-tab1-${width}.png`);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  return overflow;
}

async function runCaseProof(context, workDir, shotDir, acceptance, spec, htmlName, isSynth) {
  const prefix = isSynth ? "synthetic" : spec.slug;
  const screenshots = [];
  let checksPassed = 0;
  const check = (cond, msg) => {
    assert(cond, msg);
    checksPassed += 1;
  };
  const file = path.join(workDir, htmlName);
  const { page, runtime } = await openStandalonePage(context, file, spec.meta.issuer);
  const snap = async (name) => {
    await shot(page, shotDir, name);
    screenshots.push(name);
  };
  const ctx = { acceptance, spec, isSynth, prefix, snap, check };
  try {
    await page.setViewportSize({ width: 1440, height: 900 });
    await checkEditBasicsAndCharts(page, spec, check);
    await verifyInstrumentNamesFit(page, ctx);
    await snap(`${prefix}-edit-tab1-1440.png`);
    if (isSynth) {
      await clickTab(page, acceptance.tabs[1]);
      await snap("synthetic-edit-tab2-model-1440.png");
      await clickTab(page, acceptance.tabs[0]);
    }
    const overflow = await verifyResponsiveReader(page, ctx);
    await checkAllTabsReaderPurity(page, ctx);
    await setMode(page, "Edit", check);
    await applyEditsAndVerify(page, ctx);
    await verifyPrintParity(page, ctx);
    if (isSynth) {
      const m = spec.a3.modelEdit;
      await clickTab(page, acceptance.tabs[1]);
      await page.locator(`[data-cell="${m.cellKey}"]`).click();
      const input = box(page, "Cell value");
      await input.fill(m.editedValue);
      await input.press("Enter");
      await checkModelCell(page, m, check, "Model edit");
      await page.getByText("Manual override").waitFor();
    }
    const reopenStats = await verifySaveAndReopen(context, page, workDir, ctx);
    const mainStats = await checkRuntimeClean(page, runtime, spec.slug, check);
    return {
      slug: spec.slug,
      scope: spec.scope,
      issuer: spec.meta.issuer,
      checksPassed,
      overflow,
      consoleErrors: mainStats.consoleErrors + reopenStats.consoleErrors,
      cspErrors: mainStats.cspErrors + reopenStats.cspErrors,
      screenshots,
    };
  } finally {
    await page.close();
  }
}

async function main() {
  const outRoot = parseOutDir(process.argv.slice(2));
  const browsers = proofBrowsers();
  const acceptance = JSON.parse(await readFile(ACCEPTANCE_PATH, "utf8"));
  const assetsDir = path.join(WEB_ROOT, "dist/snapshot-assets");
  const publicDir = path.join(WEB_ROOT, "public");
  for (const p of ["snapshot.js", "snapshot.css"]) await access(path.join(assetsDir, p));
  await access(path.join(publicDir, "symbol.svg"));
  const gitArgs = { cwd: REPO_ROOT, encoding: "utf8" };
  const commit = execFileSync("git", ["rev-parse", "HEAD"], gitArgs).trim();

  const workDir = await mkdtemp(path.join(os.tmpdir(), "snapshot-proof-"));
  try {
    const gen = buildHtmlCases(workDir, assetsDir, publicDir);
    const wantRows = acceptance.syntheticFull.sources.expectedTotalRows;
    assert(gen["synthetic-full.html"][0] === wantRows, "synthetic-full row count changed");
    const tdg = acceptance.retainedTdg;
    const [, inst, debt, rep, str] = gen["retained-tdg.html"];
    assert(inst === tdg.instrumentCount && debt === tdg.totalDebt, "TDG cap mismatch");
    assert(rep === tdg.reportedEbitda && str === tdg.structuringEbitda, "TDG EBITDA mismatch");
    for (const channel of browsers) {
      const shotDir = path.join(outRoot, channel);
      await mkdir(shotDir, { recursive: true });
      const browser = await chromium.launch({ channel, headless: true });
      try {
        const context = await browser.newContext({ acceptDownloads: true });
        const cases = [];
        for (const [spec, fn, isSynth] of [
          [acceptance.syntheticFull, "synthetic-full.html", true],
          [acceptance.retainedTdg, "retained-tdg.html", false],
        ]) {
          cases.push(await runCaseProof(context, workDir, shotDir, acceptance, spec, fn, isSynth));
        }
        const outJson = `${JSON.stringify({ commit, browser: channel, cases }, null, 2)}\n`;
        await writeFile(path.join(shotDir, "summary.json"), outJson);
      } finally {
        await browser.close();
      }
    }
  } finally {
    await rm(workDir, { recursive: true, force: true });
  }
}

await main();
