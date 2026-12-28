import assert from "node:assert/strict";
import path from "node:path";

const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const F = "Scale|Market position|Leverage|Free cash flow|Liquidity|Interest cover".split("|");
const z = (s, v) => Object.fromEntries(s.split(" ").map((k) => [k, v]));
const e = z("currencies instrumentCurrencies ratingBuckets pathways portfolios watchlists", []);
const lev = (value) => ({ value, unit: "x", origin: "computed", cohort_key: CK });
const rv = { mid_3y_dm: "350", mid_ytm: "7.5", Δ1M: "-1.5" };
const rb = { runState: "Delivered", runSector: "Technology", composite: "BB-", ratingRank: 13 };
const rows = [
  ["alpha", "Alpha Corp", 2, 1, "Strong OW", "6.0", [1, 2, 3, 4, 1, 4]],
  ["beta", "Beta Labs", 2, 1, "Modest OW", "5.0", [1, 2, 3, 5, 2, 5]],
  ["gamma", "Gamma Tech", 4, 3, "MW", "4.0", [1, 3, 4, 4, 3, 5]],
  ["delta", "Delta Cloud", 4, 3, "MW", "7.0", [1, 3, 4, 5, null, 4]],
].map(([key, name, cs, vs, fr, v, sc]) => ({
  ...rb,
  ...{ key, name, creditScore: cs, valuationScore: vs, finalRecommendation: fr, rv },
  cp1: { ratio: { net_debt_to_ebitda: lev(v) } },
  factors: Object.fromEntries(F.map((l, i) => [l, sc[i]])),
}));
const tax = { l1: ["Technology"], ...z("l2 l3 subGroup deskGroup", []) };
const recs = [{ kind: "standing", key: "clo", label: "CLO" }];
const m0 = { totalCount: 4, rvLoaded: true, signalState: "ok", periods: ["FY:2025-Q4"] };
const m1 = { runStates: ["Delivered"], runSectors: tax.l1, taxonomy: tax, recReferences: recs };
const meta = { ...e, ...m0, ...m1 };
const p = (d, medianRank) => ({ date: `2026-${d}`, medianRank });
const pts = [p("09-30", 12), p("10-31", 13), p("11-30", 13)];
const trA = { historyRetained: true, snapshotCount: 3, window: "3M", hasComparison: true };
const trB = { ...z("upgrades downgrades", 1), unchanged: 2, matched: 4, total: 4 };
const tr = { ...trA, ...trB, priorMedianRank: 12, latestMedianRank: 13, trendPoints: pts };
const sVals = ["1.00", "2.50", "3.50", "4.50", "2.00", "4.50"];
const sF = F.map((label, i) => ({ label, value: sVals[i], count: i === 4 ? 3 : 4 }));
const medians = { net_lev: { value: "5.50", count: 4, traceId: "tr-l" } };
const sectors = [{ sector: "Technology", total: 4, medians, factors: sF }];
const cBand = { count: 4, min: "4.0", q1: "4.0", median: "5.0", q3: "6.0", max: "7.0" };
const cohortStats = { ...cBand, cohort_key: CK, excluded: [] };
const monA = { rated: 4, cappedCount: 0, medianRank: 13, rvLoaded: true, sectors };
const monB = { ...z("hasCovenants hasDownside", false), medianDm: "350", medianChange: "-1.5" };
const monC = { outlooks: { Stable: 4 }, runStates: { Delivered: 4 }, ratingTransitions: tr };
const recommendations = { "Strong OW": 1, "Modest OW": 1, MW: 2 };
const monitor = { ...monA, ...monB, ...monC, recommendations };
const qA = { rows, totalCount: 4, portfolioSummary: null, signalState: "ok" };
const query = { ...qA, excludedCounts: z("unverified preview missing", 0), cohortStats, monitor };
const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));

async function assertClean(page) {
  assert.deepEqual(
    await page.evaluate(() => ({
      c: /\bcomputed\b/i.test(document.body.innerText),
      w: document.documentElement.scrollWidth <= window.innerWidth,
    })),
    { c: false, w: true },
  );
}

export async function checkDesignGrillS6a(context, { endpoint, artifacts, channel }) {
  const reply = (data) => ({ schemaVersion: 2, snapshotRevision: "dg-s6a", warnings: [], data });
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    const w = String(width);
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
      await assertClean(page);
      await page.evaluate(() => document.fonts.ready);
      const shot = (s) => path.join(artifacts, `${channel}-dg-s6a-${theme}-${w}${s}.png`);
      await page.screenshot({ path: shot(""), fullPage: true });
      for (const [b, table] of [
        ["Expand Fundamental credit", "Technology per-issuer factor scores"],
        ["Expand Credit Score × Valuation", "Populated cell breakdown"],
        ["Expand Sector fundamentals", "Sector dispersion"],
        ["Expand Ratings & index", "Rating bucket breakdown"],
      ]) {
        await page.getByRole("button", { name: b }).click();
        await page.getByRole("table", { name: table }).waitFor();
        await assertClean(page);
        if (b === "Expand Fundamental credit") {
          assert.equal(await sc.getByRole("listitem").count(), 17);
          await page.screenshot({ path: shot("-expanded"), fullPage: true });
        }
      }
      await page.getByRole("tab", { name: "Transitions" }).click();
      await page.getByRole("table", { name: "Rating transition points" }).waitFor();
      await assertClean(page);
    } finally {
      await page.close();
    }
  }
}
