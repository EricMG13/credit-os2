import assert from "node:assert/strict";
import path from "node:path";

const CASES = ["light", "dim", "dark"].flatMap((t) => [1024, 1280, 1440].map((w) => [t, w]));
const mkLine = (entity, metric, vals, unit = "x", rawValues = vals) => ({
  entity,
  metric,
  rawValues,
  transformedValues: vals,
  displayValues: vals,
  units: vals.map((v) => (v == null ? null : unit)),
  origins: vals.map((v) => (v == null ? null : rawValues === vals ? "stated" : "computed")),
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
const trace = { formula: "Published series", operands: [], totalOperands: 0 };
const envelope = { schemaVersion: 2, snapshotRevision: "dg-s1", warnings: [] };
const ok = (data) => ({ json: { ...envelope, data } });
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
function routeCoverage(page, endpoint) {
  const origin = new URL(endpoint).origin;
  const match = (u) =>
    u.origin === origin && /^\/connected\/coverage\/(meta|query|series|trace\/)/.test(u.pathname);
  return page.route(match, (route) => {
    const req = route.request();
    const p = new URL(req.url()).pathname;
    if (p.endsWith("/meta")) return route.fulfill(ok(meta));
    if (p.endsWith("/query")) {
      const q = { rows, totalCount: 5, excludedCounts: zero, cohortExcluded: zero };
      return route.fulfill(ok({ ...q, cohortQualifyingCount: 0, signalState: "disconnected" }));
    }
    if (p.includes("/trace/")) return route.fulfill(ok(trace));
    const b = req.postDataJSON();
    if (b.periodKind === "FQ") {
      const periods = ["FQ:2024-Q1", "FQ:2024-Q2", "FQ:2024-Q3", "FQ:2024-Q4"];
      const series = [mkLine("alpha", "net_debt_to_ebitda", ["1.50", null, "1.80", "1.70"])];
      return route.fulfill(ok({ periods, anchorPeriod: null, series }));
    }
    if (b.metrics?.includes("revenue")) {
      const rev = mkLine("alpha", "revenue", ["100", "120"], "USD millions");
      const mgn = mkLine("alpha", "ebitda_margin", ["20.0", "22.5"], "%");
      return route.fulfill(ok({ periods: meta.periods, anchorPeriod: null, series: [rev, mgn] }));
    }
    const pct = b.transform === "pct_change";
    const idx = b.transform === "indexed_100";
    const va = pct ? ["0", "-4.2"] : idx ? ["100.0", "90.0"] : ["1.50", "1.35"];
    const vb = pct ? ["0", "12.5"] : idx ? ["100.0", "112.5"] : ["3.20", "3.60"];
    const ra = pct ? ["1.50", "1.437"] : idx ? ["1.50", "1.35"] : va;
    const rb = pct || idx ? ["3.20", "3.60"] : vb;
    const anchorPeriod = pct || idx ? "FY:2024-Q4" : null;
    const series = [
      mkLine("alpha", "net_debt_to_ebitda", va, "x", ra),
      mkLine("beta", "net_debt_to_ebitda", vb, "x", rb),
    ];
    return route.fulfill(ok({ periods: meta.periods, anchorPeriod, series }));
  });
}
export async function checkDesignGrillS1({ context, endpoint, artifacts, channel }) {
  for (const [theme, width] of CASES) {
    const page = await context.newPage();
    const shot = (n) =>
      page.screenshot({ path: path.join(artifacts, `${channel}-dg-s1-${n}.png`), fullPage: true });
    const btn = (name, exact = false) => page.getByRole("button", { name, exact });
    try {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript((t) => localStorage.setItem("credit-os:theme", t), theme);
      await routeCoverage(page, endpoint);
      await page.goto(new URL("/coverage", endpoint).href);
      await page.locator(`html[data-theme=${theme}]`).waitFor();
      await btn("Charts & compare", true).click();
      await page.getByTestId("series-path").first().waitFor();
      assert.equal(await page.getByTestId("paired-delta-card").count(), 0);
      assert.equal(await page.locator("[data-cohort-notes]").count(), 0);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      const controls = page
        .locator(".cs-cov-card")
        .filter({ has: page.getByRole("heading", { name: "Controls", exact: true }) });
      const overflow = await controls.evaluate((card) => card.scrollWidth - card.clientWidth);
      assert.ok(overflow <= 0, `Controls overflow at ${theme}/${width} by ${overflow}px`);
      await shot(`${theme}-${width}`);
      await page.getByTestId("hit-column-1").hover();
      assert.doesNotMatch(await page.getByTestId("trend-tooltip").innerText(), /computed/i);
      await btn(/^Issuers:/).click();
      const pop = page.getByRole("group", { name: "Issuers", exact: true });
      const box = await pop.boundingBox();
      assert.ok(box && box.width >= 280 && box.width <= 340);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (theme === "light" && width === 1440) await shot("controls-popover");
      await page.keyboard.press("Escape");
      assert.equal(await pop.count(), 0);
      if (theme !== "light" || width !== 1440) continue;
      await page.getByLabel("Period kind").selectOption("FQ");
      assert.match((await page.getByTestId("series-path").getAttribute("d")) ?? "", /^M [^ML]+ M /);
      await btn("Hide controls").click();
      assert.equal(await page.getByTestId("active-controls-count").innerText(), "1 active");
      await shot("controls-collapsed");
      await btn("Show controls").click();
      await page.getByLabel("Period kind").selectOption("");
      await page.getByLabel("Transform").selectOption("pct_change");
      await page.getByText("Base: FY24 = 0.0%").waitFor();
      const rule = page.getByTestId("baseline-rule");
      await rule.waitFor({ state: "attached" });
      assert.equal(await rule.getAttribute("stroke"), "var(--color-border-control)");
      assert.equal(await rule.getAttribute("stroke-dasharray"), "4 3");
      const y1 = await rule.getAttribute("y1");
      assert.ok(y1 !== null && y1 === (await rule.getAttribute("y2")));
      assert.doesNotMatch(await page.locator("body").innerText(), /computed/i);
      await btn("Data Table", true).click();
      await page.getByText("(4.2%)").waitFor();
      await btn("Chart", true).click();
      await page.getByLabel("Transform").selectOption("indexed_100");
      await page.getByText("Base: FY24 = 100").waitFor();
      await page.locator('section.cs-cov-card footer [aria-label="Trace FY24"]').waitFor();
      const rmChip = btn("Remove filter Alpha Credit");
      await rmChip.click();
      await rmChip.waitFor({ state: "detached" });
      await btn(/^Issuers:/).click();
      await pop.getByRole("searchbox", { name: "Search Issuers" }).fill("epsilon");
      assert.equal(await pop.getByRole("checkbox").count(), 1);
      await pop.getByRole("searchbox", { name: "Search Issuers" }).fill("");
      await pop.getByRole("button", { name: "Select all" }).click();
      assert.equal(await pop.getByRole("checkbox", { checked: true }).count(), 5);
      await pop.getByRole("button", { name: "Clear" }).click();
      assert.equal(await pop.getByRole("checkbox", { checked: true }).count(), 0);
      await pop.getByRole("checkbox", { name: "Alpha Credit" }).check();
      await page.keyboard.press("Escape");
      assert.equal(await pop.count(), 0);
      await page.getByLabel("Transform").selectOption("raw");
      await page.getByLabel("Chart template").selectOption("Revenue Bars + Margin Line");
      const sum = page.getByRole("list", { name: "Series summary" });
      for (const t of ["EBITDA margin", "+$20m", "+250bps"]) {
        await sum.getByText(t).waitFor();
      }
    } finally {
      await page.close();
    }
  }
  return CASES.map(([theme, width]) => ({ theme, width }));
}
