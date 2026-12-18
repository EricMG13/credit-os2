import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1440, 1280, 1024].map((w) => [t, w]));
const PACKS = [
  "Credit Overview",
  "Full Financials",
  "Market & RV",
  "Credit Scorecard",
  "Risk, Covenants & Posture",
];
const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const lev = (value) => ({ value, unit: "x", origin: "computed", cohort_key: CK });
const ranks = { "BB-": 13, "B+": 14, BBB: 9 };
const rows = [
  ["alpha", "Alpha Corp", "Technology", "6.0", ["5.0", "5.5", "6.0"], "BB-", 2, "Strong OW"],
  ["beta", "Beta Labs", "Energy", "7.5", ["6.8", "7.1", "7.5"], "B+", 4, "MW"],
  ["gamma", "Gamma Tech", "Industrials", "3.2", ["3.5", "3.3", "3.2"], "BBB", 1, "Modest OW"],
].map(([key, name, runSector, v, pts, composite, creditScore, finalRecommendation]) => ({
  key,
  name,
  runFolder: `dg-s5-${key}`,
  runState: "Delivered",
  runSector,
  composite,
  ratingRank: ranks[composite],
  creditScore,
  status: "proposed",
  finalRecommendation,
  cp1: {
    ratio: { net_debt_to_ebitda: lev(v) },
    series: { net_debt_to_ebitda: pts.map((value) => ({ value })) },
  },
  rv: { mid_3y_dm: "350", Δ1M: "-1.5" },
  ratings: [{ agency: "S&P", symbol: composite, date: "2025-12-31", watch: null }],
}));
const empties = Object.fromEntries(
  "currencies,instrumentCurrencies,ratingBuckets,pathways,portfolios,watchlists"
    .split(",")
    .map((k) => [k, []]),
);
const creditBands = { leverage: [5.5, 7] };
const taxonomy = { l1: ["Technology", "Energy"], l2: [], l3: [], subGroup: [], deskGroup: [] };
const mBase = { ...empties, totalCount: 3, rvLoaded: true, signalState: "ok", creditBands };
const mLists = { runStates: ["Delivered"], runSectors: ["Technology"], periods: ["FY:2025-Q4"] };
const recReferences = [{ kind: "standing", key: "clo", label: "CLO" }];
const meta = { ...mBase, ...mLists, taxonomy, recReferences };
const band = { min: "3.2", q1: "3.2", median: "6.0", q3: "7.5", max: "7.5" };
const cohortStats = { count: 3, ...band, cohort_key: CK, excluded: [] };
const query = {
  rows,
  totalCount: 3,
  portfolioSummary: null,
  signalState: "ok",
  excludedCounts: { unverified: 0, preview: 0, missing: 0 },
  cohortStats,
  creditBands,
};
const instrumentTerms = {
  alpha: ["DG-S5 Alpha TLB", "USD", "2031-11-15"],
  beta: ["DG-S5 Beta term loan", "GBP", "2032-01-12"],
  gamma: ["DG-S5 Gamma term loan", "EUR", "2033-06-18"],
};
const instrumentQuery = {
  ...query,
  rows: rows.map((row) => {
    const [loanName, currency, maturity] = instrumentTerms[row.key];
    return {
      ...row,
      issuerKey: row.key,
      key: `instrument:${row.key}`,
      currency,
      rv: { ...row.rv, "Loan Name": loanName, Maturity: maturity },
    };
  }),
};

async function checkInstrumentIdentity(page, table) {
  const identities = [
    ["Alpha Corp", "DG-S5 Alpha TLB · USD · 2031-11-15", "/report/dg-s5-alpha"],
    ["Beta Labs", "DG-S5 Beta term loan · GBP · 2032-01-12", "/report/dg-s5-beta"],
    ["Gamma Tech", "DG-S5 Gamma term loan · EUR · 2033-06-18", "/report/dg-s5-gamma"],
  ];
  for (const [borrower, caption, href] of identities) {
    const link = { name: borrower, exact: true };
    const row = table.getByRole("row").filter({ has: page.getByRole("link", link) });
    await row.getByText(caption, { exact: true }).waitFor();
    assert.equal(await row.count(), 1);
    assert.equal(await row.getByRole("link", link).getAttribute("href"), href);
    await row
      .getByRole("checkbox", { name: `Select ${borrower} · ${caption}`, exact: true })
      .waitFor();
  }
  assert.doesNotMatch(await table.innerText(), /instrument:(?:alpha|beta|gamma)/u);
  assert.equal(await table.locator('[title^="instrument:"]').count(), 0);
}

async function checkToolbar(ws, tabs, mode, count, cols, disp, exp) {
  const controls = [tabs, mode, count, cols, disp, exp, ws];
  const boxes = await Promise.all(controls.map((locator) => locator.boundingBox()));
  const [tabBox, modeBox, countBox, columnsBox, displayBox, exportBox, workspaceBox] = boxes;
  assert.ok(tabBox && modeBox && tabBox.y + tabBox.height <= modeBox.y + 2);
  const rowCenter = modeBox.y + modeBox.height / 2;
  for (const box of [countBox, columnsBox, displayBox, exportBox]) {
    assert.ok(box && Math.abs(box.y + box.height / 2 - rowCenter) <= 1, "One toolbar row");
  }
  assert.ok(exportBox && workspaceBox);
  assert.ok(exportBox.x + exportBox.width <= workspaceBox.x + workspaceBox.width + 1);
  assert.ok(await exp.evaluate((b) => b.scrollWidth <= b.clientWidth + 1), "Export is unclipped");
}

async function checkWorkspace(ws) {
  const ok = await ws.evaluate((node) => {
    const q = (s) => node.querySelectorAll(`[aria-label="Screener table"] ${s}`).length;
    return {
      dots: q("[data-temperature]"),
      comp: /\bcomputed\b/i.test(node.innerText),
      pastels: q('[class*="bg-pastel-"]'),
      fit: document.documentElement.scrollWidth <= window.innerWidth,
    };
  });
  assert.deepEqual(ok, { dots: 0, comp: false, pastels: 0, fit: true });
  const help = await ws.locator("[title]:visible").evaluateAll((els) => els.map((el) => el.title));
  assert.doesNotMatch(help.join("\n"), /\bcomputed\b/i);
}

async function checkPopoverStack(trigger) {
  const actual = await trigger.evaluate((button) => {
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    const bar = button.closest("section").querySelector('[aria-label="Selection actions"]');
    const panelRect = panel.getBoundingClientRect();
    const barRect = bar.getBoundingClientRect();
    const left = Math.max(panelRect.left, barRect.left);
    const right = Math.min(panelRect.right, barRect.right);
    const top = Math.max(panelRect.top, barRect.top);
    const bottom = Math.min(panelRect.bottom, barRect.bottom);
    const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
    return {
      popup: getComputedStyle(panel).zIndex,
      selection: getComputedStyle(bar).zIndex,
      receivesPointer: left < right && top < bottom && panel.contains(hit),
    };
  });
  assert.deepEqual(actual, { popup: "40", selection: "20", receivesPointer: true });
}

export async function checkDesignGrillS5(context, { endpoint, artifacts, channel }) {
  const reply = (data) => ({ schemaVersion: 2, snapshotRevision: "dg-s5", warnings: [], data });
  for (const [theme, w] of CASES) {
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width: w, height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      await page.route("**/connected/coverage/meta", (r) => r.fulfill({ json: reply(meta) }));
      await page.route("**/connected/coverage/query", (r) => {
        const data = r.request().postDataJSON().mode === "instruments" ? instrumentQuery : query;
        return r.fulfill({ json: reply(data) });
      });
      const url = new URL("/coverage", endpoint);
      url.searchParams.set("lens", "screener");
      await page.goto(url.href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const ws = page.getByRole("region", { name: "Screener workspace", exact: true });
      const tbl = ws.getByRole("table", { name: "Screener table", exact: true });
      await tbl.getByRole("row", { name: /Alpha Corp/ }).waitFor();
      assert.equal(
        await tbl.getByRole("link", { name: "Alpha Corp", exact: true }).getAttribute("href"),
        "/report/dg-s5-alpha",
      );
      const tabs = ws.getByRole("tablist", { name: "Column packs" });
      const activeTab = tabs.getByRole("tab", { name: PACKS[0], exact: true });
      assert.equal(await tabs.getByRole("tab").count(), 5);
      assert.equal(await activeTab.getAttribute("aria-selected"), "true");
      await ws.getByText("3 issuers", { exact: true }).waitFor();
      const mode = ws.getByRole("group", { name: "Screener mode" });
      const issuers = mode.getByRole("button", { name: "Issuers" });
      assert.equal(await issuers.getAttribute("aria-pressed"), "true");
      const cols = ws.getByRole("button", { name: /^Columns \d+$/ });
      const disp = ws.getByRole("button", { name: "Display", exact: true });
      const exp = ws.getByRole("button", { name: "Export CSV", exact: true });
      await page.evaluate(() => document.fonts.ready);
      const shot = (s) => path.join(artifacts, `${channel}-dg-s5-${theme}-${w}${s}.png`);
      await page.screenshot({ path: shot(""), fullPage: true });
      for (const label of ["Issuers", "Instruments"]) {
        const button = mode.getByRole("button", { name: label, exact: true });
        await button.click();
        assert.equal(await button.getAttribute("aria-pressed"), "true");
        const count = ws.getByText(`3 ${label.toLowerCase()}`, { exact: true });
        if (label === "Instruments") await checkInstrumentIdentity(page, tbl);
        for (const pack of PACKS) {
          const tab = tabs.getByRole("tab", { name: pack, exact: true });
          await tab.click();
          assert.equal(await tab.getAttribute("aria-selected"), "true");
          await exp.and(page.locator(":enabled")).waitFor();
          await page.evaluate(() => document.fonts.ready);
          await checkToolbar(ws, tabs, mode, count, cols, disp, exp);
          await checkWorkspace(ws);
          for (const trigger of [cols, disp]) {
            await trigger.click();
            assert.equal(await trigger.getAttribute("aria-expanded"), "true");
            await checkWorkspace(ws);
            await page.keyboard.press("Escape");
          }
        }
      }
      if (theme !== "light" || w !== 1440) continue;
      await issuers.click();
      await activeTab.click();
      await tbl.getByRole("checkbox", { name: "Select Alpha Corp", exact: true }).click();
      await cols.click();
      await checkPopoverStack(cols);
      await ws.getByRole("checkbox", { name: "Currency" }).click();
      await ws.getByRole("button", { name: "Columns 10", exact: true }).waitFor();
      assert.equal(await tabs.getByRole("tab", { selected: true }).count(), 0);
      await page.keyboard.press("Escape");
      await disp.click();
      await checkPopoverStack(disp);
      await page.getByRole("switch", { name: "Sparklines" }).click();
      await page.getByRole("switch", { name: "Pastel Shading" }).click();
      await tbl.locator(".bg-pastel-amber-fill").first().waitFor();
      await tbl.getByRole("img", { name: "Net leverage trend" }).first().waitFor();
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({ path: shot("-display"), fullPage: true });
      await page.keyboard.press("Escape");
      assert.equal(await disp.getAttribute("aria-expanded"), "false");
      assert.equal(await disp.evaluate((n) => n === document.activeElement), true);
    } finally {
      await page.close();
    }
  }
}
