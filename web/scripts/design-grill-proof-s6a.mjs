import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light:1440", "dim:1440", "dark:1440", "light:1024", "light:1280"];
const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const F = "Scale|Market position|Leverage|Free cash flow|Liquidity|Interest cover".split("|");
const lev = (value) => ({ value, unit: "x", origin: "computed", cohort_key: CK });
const rv = { mid_3y_dm: "350", mid_ytm: "7.5", Δ1M: "-1.5" };
const rb = { runState: "Delivered", runSector: "Technology", composite: "BB-", ratingRank: 13 };
const makeRow = ([key, name, v, creditScore, valuationScore, finalRecommendation, sc]) => ({
  ...rb,
  key,
  name,
  creditScore,
  valuationScore,
  finalRecommendation,
  cp1: { ratio: { net_debt_to_ebitda: lev(v) } },
  rv,
  factors: Object.fromEntries(F.map((label, i) => [label, sc[i]])),
});
const rows = [
  ["alpha", "Alpha Corp", "6.0", 2, 1, "Strong OW", [1, 2, 3, 4, 1, 4]],
  ["beta", "Beta Labs", "5.0", 2, 1, "Modest OW", [1, 2, 3, 5, 2, 5]],
  ["gamma", "Gamma Tech", "4.0", 4, 3, "MW", [1, 3, 4, 4, 3, 5]],
  ["delta", "Delta Cloud", "7.0", 4, 3, "MW", [1, 3, 4, 5, null, 4]],
].map(makeRow);
const emptyKeys = "currencies,instrumentCurrencies,ratingBuckets,pathways,portfolios,watchlists";
const empties = Object.fromEntries(emptyKeys.split(",").map((k) => [k, []]));
const metaA = { totalCount: 4, rvLoaded: true, signalState: "ok" };
const metaB = { runStates: ["Delivered"], runSectors: ["Technology"], periods: ["FY:2025-Q4"] };
const taxonomy = { l1: ["Technology"], l2: [], l3: [], subGroup: [], deskGroup: [] };
const recReferences = [{ kind: "standing", key: "clo", label: "CLO" }];
const meta = { ...empties, ...metaA, ...metaB, taxonomy, recReferences };
const pt = (date, medianRank) => ({ date, medianRank });
const pts = [pt("2026-09-30", 12), pt("2026-11-30", 13)];
const trA = { historyRetained: true, snapshotCount: 3, window: "3M", hasComparison: true };
const trB = { upgrades: 1, downgrades: 1, unchanged: 2, matched: 4, total: 4 };
const tr = { ...trA, ...trB, priorMedianRank: 12, latestMedianRank: 13, trendPoints: pts };
const statBand = { min: "4.0", q1: "4.0", median: "5.0", q3: "6.0", max: "7.0" };
const cohortStats = { count: 4, ...statBand, cohort_key: CK, excluded: [] };
const monA = { rated: 4, cappedCount: 0, medianRank: 13, rvLoaded: true, hasCovenants: false };
const monB = { hasDownside: false, medianDm: "350", medianChange: "-1.5", ratingTransitions: tr };
const monC = { outlooks: { Stable: 4 }, runStates: { Delivered: 4 } };
const recommendations = { "Strong OW": 1, "Modest OW": 1, MW: 2 };
const monitor = { ...monA, ...monB, ...monC, recommendations };
const excludedCounts = { unverified: 0, preview: 0, missing: 0 };
const qBase = { rows, totalCount: 4, portfolioSummary: null, signalState: "ok" };
const query = { ...qBase, excludedCounts, cohortStats, monitor };

export async function checkDesignGrillS6a(context, { endpoint, artifacts, channel }) {
  const reply = (data) => ({ schemaVersion: 2, snapshotRevision: "dg-s6a", warnings: [], data });
  for (const spec of CASES) {
    const [theme, w] = spec.split(":");
    const width = Number(w);
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((v) => localStorage.setItem("credit-os:theme", v), theme);
      await page.route("**/connected/coverage/meta", (r) => r.fulfill({ json: reply(meta) }));
      await page.route("**/connected/coverage/query", (r) => r.fulfill({ json: reply(query) }));
      await page.goto(new URL("/coverage", endpoint).href);
      await page.locator(`html[data-theme="${theme}"]`).waitFor();
      const sc = page.getByRole("region", { name: "Fundamental credit", exact: true });
      await sc.getByText("n = 4", { exact: true }).waitFor();
      await page.getByRole("button", { name: /Recommendation reference/ }).click();
      const res = page.waitForResponse("**/connected/coverage/query");
      await Promise.all([res, page.getByRole("option", { name: "Standing · CLO" }).click()]);
      await page.getByText("Updating issuer filter…").waitFor({ state: "detached" });
      assert.equal(await sc.getByRole("listitem").count(), 6);
      assert.equal(await sc.getByText("3 / 4", { exact: true }).count(), 1);
      assert.equal(await sc.getByText("4 / 4", { exact: true }).count(), 0);
      assert.ok((await sc.locator("[data-score-dot]").count()) >= 6);
      const sum = page.getByRole("table", { name: "Monitor Summary Table" });
      assert.equal(await sum.locator("[data-temperature]").count(), 0);
      const ok = await page.evaluate(() => ({
        c: /\bcomputed\b/i.test(document.body.innerText),
        w: document.documentElement.scrollWidth <= window.innerWidth,
      }));
      assert.deepEqual(ok, { c: false, w: true });
      await page.evaluate(() => document.fonts.ready);
      const shot = (s) => path.join(artifacts, `${channel}-dg-s6a-${theme}-${w}${s}.png`);
      await page.screenshot({ path: shot(""), fullPage: true });
      if (width < 1280) continue;
      await sc.getByRole("button", { name: "Expand Fundamental credit" }).click();
      assert.equal(await sc.getByRole("listitem").count(), 17);
      await sc.getByRole("table", { name: "Technology per-issuer factor scores" }).waitFor();
      await page.screenshot({ path: shot("-expanded"), fullPage: true });
      if (theme !== "light" || width !== 1440) continue;
      for (const [b, t] of [
        ["Expand Credit Score × Valuation", "Populated cell breakdown"],
        ["Expand Sector fundamentals", "Sector dispersion"],
        ["Expand Ratings & index", "Rating bucket breakdown"],
      ]) {
        await page.getByRole("button", { name: b }).click();
        await page.getByRole("table", { name: t }).waitFor();
      }
    } finally {
      await page.close();
    }
  }
}
