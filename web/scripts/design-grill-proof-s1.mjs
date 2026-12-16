import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));
const mkLine = (entity, metric, vals, unit = "x") => ({
  entity,
  metric,
  rawValues: vals,
  transformedValues: vals,
  displayValues: vals,
  units: vals.map((v) => (v == null ? null : unit)),
  origins: vals.map(() => "stated"),
  note: null,
  excludedFromTransform: false,
  traceId: `tr-${entity}-${metric}`,
});
const cell = (p, value) => ({
  metric: "net_debt_to_ebitda",
  period_label: p,
  value,
  unit: "x",
  origin: "stated",
  cohort_key: [...p.split(":"), "group", "multiple", "USD"],
  note: null,
  gap_reason: null,
});
const rows = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"].map((n, i) => ({
  key: n.toLowerCase(),
  name: `${n} Credit`,
  runState: "Delivered",
  runSector: "Industrials",
  ratios: {
    "FY:2024-Q4": { net_debt_to_ebitda: cell("FY:2024-Q4", String(1.5 + i * 0.4)) },
    "FY:2025-Q4": { net_debt_to_ebitda: cell("FY:2025-Q4", String(1.4 + i * 0.4)) },
  },
}));
const zero = { unverified: 0, preview: 0, missing: 0 };
const meta = {
  totalCount: 5,
  rvLoaded: false,
  taxonomy: { l1: [], l2: [], l3: [], subGroup: [], deskGroup: [] },
  runSectors: ["Industrials"],
  runStates: ["Delivered"],
  pathways: [],
  currencies: ["USD"],
  instrumentCurrencies: ["USD"],
  ratingBuckets: [],
  portfolios: [],
  recReferences: [],
  watchlists: [],
  periods: ["FY:2024-Q4", "FY:2025-Q4"],
  signalState: "disconnected",
};
async function routeCoverage(page, endpoint) {
  const origin = new URL(endpoint).origin;
  const ok = (data) => ({
    json: { schemaVersion: 2, snapshotRevision: "dg-s1", warnings: [], data },
  });
  const match = (u) =>
    u.origin === origin && /^\/connected\/coverage\/(meta|query|series|trace\/)/.test(u.pathname);
  await page.route(match, async (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (p.endsWith("/meta")) return route.fulfill(ok(meta));
    if (p.endsWith("/query")) {
      return route.fulfill(
        ok({
          rows,
          totalCount: 5,
          excludedCounts: zero,
          cohortExcluded: zero,
          cohortStats: null,
          cohortTraceId: null,
          cohortQualifyingCount: 0,
          portfolioSummary: null,
          signalState: "disconnected",
        }),
      );
    }
    if (p.includes("/trace/")) {
      return route.fulfill(ok({ formula: "Published series", operands: [], totalOperands: 0 }));
    }
    const b = req.postDataJSON();
    if (b.periodKind === "FQ") {
      return route.fulfill(
        ok({
          periods: ["FQ:2024-Q1", "FQ:2024-Q2", "FQ:2024-Q3", "FQ:2024-Q4"],
          anchorPeriod: null,
          series: [mkLine("alpha", "net_debt_to_ebitda", ["1.50", null, "1.80", "1.70"])],
        }),
      );
    }
    if (b.metrics?.includes("revenue")) {
      return route.fulfill(
        ok({
          periods: ["FY:2024-Q4", "FY:2025-Q4"],
          anchorPeriod: null,
          series: [
            mkLine("alpha", "revenue", ["100", "120"], "USD millions"),
            mkLine("alpha", "ebitda_margin", ["20.0", "22.5"], "%"),
          ],
        }),
      );
    }
    const pct = b.transform === "pct_change";
    const idx = b.transform === "indexed_100";
    const va = pct ? ["0", "-4.2"] : idx ? ["100.0", "90.0"] : ["1.50", "1.35"];
    const vb = pct ? ["0", "12.5"] : idx ? ["100.0", "112.5"] : ["3.20", "3.60"];
    return route.fulfill(
      ok({
        periods: ["FY:2024-Q4", "FY:2025-Q4"],
        anchorPeriod: pct || idx ? "FY:2024-Q4" : null,
        series: [
          mkLine("alpha", "net_debt_to_ebitda", va),
          mkLine("beta", "net_debt_to_ebitda", vb),
        ],
      }),
    );
  });
}
export async function checkDesignGrillS1({ context, endpoint, artifacts, channel }) {
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((t) => localStorage.setItem("credit-os:theme", t), theme);
      await routeCoverage(page, endpoint);
      await page.goto(new URL("/coverage", endpoint).href);
      await page.locator(`html[data-theme=${theme}]`).waitFor();
      await page.getByRole("button", { name: "Charts & compare", exact: true }).click();
      await page.getByTestId("series-path").first().waitFor();
      assert.equal(await page.getByTestId("paired-delta-card").count(), 0);
      assert.equal(await page.locator("[data-cohort-notes]").count(), 0);
      assert.ok(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      );
      await page.screenshot({
        path: path.join(artifacts, `${channel}-dg-s1-${theme}-${width}.png`),
        fullPage: true,
      });
      await page.getByTestId("hit-column-1").hover();
      assert.doesNotMatch(await page.getByTestId("trend-tooltip").innerText(), /computed/i);
      await page.getByRole("button", { name: /^Issuers:/ }).click();
      const box = await page.getByRole("group", { name: "Issuers" }).boundingBox();
      assert.ok(box && box.width >= 280 && box.width <= 340);
      assert.ok(
        await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
      );
      if (theme === "light" && width === 1440) {
        await page.screenshot({
          path: path.join(artifacts, `${channel}-dg-s1-controls-popover.png`),
          fullPage: true,
        });
      }
      await page.keyboard.press("Escape");
      if (theme === "light" && width === 1440) {
        await page.getByLabel("Period kind").selectOption("FQ");
        const d = (await page.getByTestId("series-path").getAttribute("d")) ?? "";
        assert.match(d, /^M [^ML]+ M /);
        await page.getByRole("button", { name: "Hide controls" }).click();
        assert.equal(await page.getByTestId("active-controls-count").innerText(), "1 active");
        await page.screenshot({
          path: path.join(artifacts, `${channel}-dg-s1-controls-collapsed.png`),
          fullPage: true,
        });
        await page.getByRole("button", { name: "Show controls" }).click();
        await page.getByLabel("Period kind").selectOption("");
        await page.getByLabel("Transform").selectOption("pct_change");
        await page.getByText("Base: FY24 = 0.0%").waitFor();
        await page.getByTestId("baseline-rule").waitFor();
        await page.getByRole("button", { name: "Data Table", exact: true }).click();
        await page.getByText("(4.2%)").waitFor();
        await page.getByRole("button", { name: "Chart", exact: true }).click();
        await page.getByLabel("Transform").selectOption("indexed_100");
        await page.getByText("Base: FY24 = 100").waitFor();
        await page.getByRole("button", { name: "Remove filter Alpha Credit" }).click();
        await page.getByRole("button", { name: /^Issuers:/ }).click();
        const pop = page.getByRole("group", { name: "Issuers" });
        await pop.getByRole("searchbox", { name: "Search Issuers" }).fill("epsilon");
        assert.equal(await pop.getByRole("checkbox").count(), 1);
        await pop.getByRole("searchbox", { name: "Search Issuers" }).fill("");
        await pop.getByRole("button", { name: "Select all" }).click();
        await pop.getByRole("button", { name: "Clear" }).click();
        await pop.getByRole("checkbox", { name: "Alpha Credit" }).check();
        await page.keyboard.press("Escape");
        await page.getByLabel("Transform").selectOption("raw");
        await page.getByLabel("Chart template").selectOption("Revenue Bars + Margin Line");
        const sum = page.getByRole("list", { name: "Series summary" });
        await sum.getByText("EBITDA margin").waitFor();
        await sum.getByText("+$20m").waitFor();
        await sum.getByText("+250bps").waitFor();
      }
    } finally {
      await page.close();
    }
  }
  return CASES.map(([theme, width]) => ({ theme, width }));
}
