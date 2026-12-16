import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light:1440", "dim:1440", "dark:1440", "light:1024", "light:1280"];
const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const lev = (value) => ({ value, unit: "x", origin: "computed", cohort_key: CK });
const rows = [
  ["alpha", "Alpha Corp", "Technology", "6.0", ["5.0", "5.5", "6.0"], "BB-", 2, "Strong OW"],
  ["beta", "Beta Labs", "Energy", "7.5", ["6.8", "7.1", "7.5"], "B+", 4, "MW"],
  ["gamma", "Gamma Tech", "Industrials", "3.2", ["3.5", "3.3", "3.2"], "BBB", 1, "Modest OW"],
].map(([key, name, runSector, v, pts, composite, creditScore, finalRecommendation]) => ({
  key,
  name,
  runState: "Delivered",
  runSector,
  composite,
  ratingRank: 13,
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
const band = { min: "3.2", q1: "3.2", median: "5.0", q3: "7.5", max: "7.5" };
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

export async function checkDesignGrillS5(context, { endpoint, artifacts, channel }) {
  const reply = (data) => ({ schemaVersion: 2, snapshotRevision: "dg-s5", warnings: [], data });
  for (const spec of CASES) {
    const [theme, w] = spec.split(":");
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width: Number(w), height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      await page.route("**/connected/coverage/meta", (r) => r.fulfill({ json: reply(meta) }));
      await page.route("**/connected/coverage/query", (r) => r.fulfill({ json: reply(query) }));
      const url = new URL("/coverage", endpoint);
      url.searchParams.set("lens", "screener");
      await page.goto(url.href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const ws = page.getByRole("region", { name: "Screener workspace", exact: true });
      const tbl = ws.getByRole("table", { name: "Screener table", exact: true });
      await tbl.getByRole("row", { name: /Alpha Corp/ }).waitFor();
      const tabs = ws.getByRole("tablist", { name: "Column packs" });
      const activeTab = tabs.getByRole("tab", { name: "Credit Overview" });
      assert.equal(await tabs.getByRole("tab").count(), 5);
      assert.equal(await activeTab.getAttribute("aria-selected"), "true");
      await ws.getByText("3 issuers", { exact: true }).waitFor();
      const mode = ws.getByRole("group", { name: "Screener mode" });
      const issuers = mode.getByRole("button", { name: "Issuers" });
      assert.equal(await issuers.getAttribute("aria-pressed"), "true");
      const cols = ws.getByRole("button", { name: "Columns 9", exact: true });
      const disp = ws.getByRole("button", { name: "Display", exact: true });
      const exp = ws.getByRole("button", { name: "Export CSV", exact: true });
      const [tB, mB, eB, wB] = await Promise.all([
        tabs.boundingBox(),
        mode.boundingBox(),
        exp.boundingBox(),
        ws.boundingBox(),
      ]);
      assert.ok(tB && mB && tB.y + tB.height <= mB.y + 2);
      assert.ok(eB && wB && eB.x + eB.width <= wB.x + wB.width + 1);
      const ok = await ws.evaluate((node) => {
        const b = node.querySelector('button[aria-label="Export CSV"]');
        return {
          dots: node.querySelectorAll('[aria-label="Screener table"] [data-temperature]').length,
          comp: /\bcomputed\b/i.test(node.innerText),
          pastels: node.querySelectorAll('[aria-label="Screener table"] [class*="bg-pastel-"]')
            .length,
          fit: document.documentElement.scrollWidth <= window.innerWidth,
          clip: Boolean(b && b.scrollWidth > b.clientWidth + 1),
        };
      });
      assert.deepEqual(ok, { dots: 0, comp: false, pastels: 0, fit: true, clip: false });
      await page.evaluate(() => document.fonts.ready);
      const shot = (s) => path.join(artifacts, `${channel}-dg-s5-${theme}-${w}${s}.png`);
      await page.screenshot({ path: shot(""), fullPage: true });
      if (theme !== "light" || w !== "1440") continue;
      await cols.click();
      await ws.getByRole("checkbox", { name: "Currency" }).click();
      await ws.getByRole("button", { name: "Columns 10", exact: true }).waitFor();
      assert.equal(await tabs.getByRole("tab", { selected: true }).count(), 0);
      await page.keyboard.press("Escape");
      await disp.click();
      await page.getByRole("switch", { name: "Sparklines" }).click();
      await page.getByRole("switch", { name: "Pastel Shading" }).click();
      await tbl.locator(".bg-pastel-amber-fill").first().waitFor();
      await tbl.getByRole("img", { name: "Net leverage trend" }).first().waitFor();
      await page.screenshot({ path: shot("-display"), fullPage: true });
      await page.keyboard.press("Escape");
      assert.equal(await disp.getAttribute("aria-expanded"), "false");
      assert.equal(await disp.evaluate((n) => n === document.activeElement), true);
    } finally {
      await page.close();
    }
  }
}
