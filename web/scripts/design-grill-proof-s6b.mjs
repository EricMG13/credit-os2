import assert from "node:assert/strict";
import path from "node:path";

const role = (r, type, name, exact = true) => r.getByRole(type, { name, exact });
const click = (r, name, type = "button") => role(r, type, name).click();
const Z = [];
const env = (data) => ({
  schemaVersion: 2,
  snapshotRevision: "dg6b",
  generatedAt: "2026-01-01",
  warnings: Z,
  data,
});
const stress = { base_scenario: "s00", downside_scenario: "s02", metric: "Net leverage (×)" };
const recoveryClasses = [{ class_name: "2L Notes", recovery_pct: "55.0", is_fulcrum: true }];
const baseRecovery = { scenario: "Base", fulcrum_class: "2L Notes", classes: recoveryClasses };
const covRows = [1, 2, 3, 4, 5].map((n) => ({
  key: `issuer-${n}`,
  name: `Issuer ${n}`,
  runState: "Delivered",
  runAsOf: "2026-01-01",
  creditScore: n,
  rv: { Currency: "USD", mid_3y_dm: Number(n === 1) },
  ...(n === 1 && {
    traceId: "tr-1",
    composite: "B+",
    cp1: { ratio: { net_debt_to_ebitda: { value: "3.25", unit: "x", origin: "computed" } } },
    maturities: {
      coverage_24m_ratio: "2.1",
      coverage_24m_status: "computed",
      annual_bars: [{ period: "FY2027", amount: "500", unit: "US$m" }],
      total_liquidity: "675",
    },
    downside: {
      scenarios: [{ scenario_id: "s02", name: "Stress", ebitda_decline: "-20%" }],
      dumbbells: [{ ...stress, base_value: "3.0", downside_value: "4.5" }],
    },
    recovery: { scenarios: { Base: baseRecovery } },
  }),
}));
const covReplies = {
  "/connected/screens": { screens: Z },
  "/connected/watchlists": { watchlists: Z },
  "/connected/coverage/meta": env({
    runStates: ["Delivered"],
    runSectors: ["Industrials"],
    ratingBuckets: ["B"],
    currencies: ["USD"],
    instrumentCurrencies: ["USD"],
    taxonomy: { l1: ["Industrials"], l2: Z, l3: Z, subGroup: Z, deskGroup: Z },
    periods: ["FY:2025-Q4"],
    totalCount: 5,
    rvLoaded: true,
    signalState: null,
    pathways: Z,
    portfolios: Z,
    recReferences: Z,
    watchlists: Z,
  }),
  "/connected/coverage/query": env({
    rows: covRows,
    totalCount: 5,
    excludedCounts: { unverified: 0, preview: 0 },
  }),
  "/connected/coverage/series": env({ periods: ["FY:2025-Q4"], anchorPeriod: null, series: Z }),
  "/connected/coverage/compare": env({
    columns: [
      { ...covRows[0], isBenchmark: true, deltaVsBenchmark: {} },
      { ...covRows[1], isBenchmark: false, deltaVsBenchmark: { "rec.credit_score": "1" } },
    ],
  }),
  "/connected/coverage/issuer/issuer-1": env({
    ...covRows[0],
    tranches: [{ key: "t1", assetClass: "TLB", composite: "B+" }],
  }),
  "/connected/coverage/trace/tr-1": env({
    formula: "Net debt / EBITDA",
    totalOperands: 2,
    operands: [
      { metric: "Net leverage", value: "3.25", unit: "x", origin: "computed" },
      { metric: "EBITDA", value: "100", unit: "$m", origin: "stated" },
    ],
  }),
};

async function assertNoOverflow(locator, label) {
  const overflow = await locator.evaluate((el) => {
    const root = document.documentElement;
    return Math.max(el.scrollWidth - el.clientWidth, root.scrollWidth - window.innerWidth);
  });
  assert.ok(overflow <= 0, `${label} overflowed by ${overflow}px`);
}
async function assertClean(locator, label) {
  const contents = await locator.evaluate((el) => [
    el.innerText,
    ...[el, ...el.querySelectorAll("[title], [aria-label]")]
      .filter(
        (node) => node.getClientRects().length && getComputedStyle(node).visibility === "visible",
      )
      .flatMap((node) => [node.getAttribute("title"), node.getAttribute("aria-label")]),
  ]);
  const leaked = contents.find((value) => /\bcomputed\b/iu.test(value ?? ""));
  assert.equal(leaked, undefined, `${label} leaked provenance`);
}

async function assertPill(locator, label) {
  const ok = await locator.evaluate((el) => {
    const { borderTopWidth, borderRadius } = getComputedStyle(el);
    return parseFloat(borderTopWidth) > 0 && parseFloat(borderRadius) > 0;
  });
  assert.ok(ok, `${label} needs rounded active border`);
}

async function checkCase(page, { endpoint, run, artifacts, channel, theme, width }) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
  const tag = `${theme}-${width}`;
  const shot = (n) => page.screenshot({ path: path.join(artifacts, `${channel}-dg-s6b-${n}`) });
  const goto = (u) => page.goto(new URL(u, endpoint).href);
  const report = `/report/${encodeURIComponent(run)}`;
  const main = page.locator("main");
  await goto(`${report}#modules/CP-2D`);
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  const bridge = role(main, "region", "Liquidity bridge");
  const image = role(bridge, "img", /Liquidity bridge.*900.*570/u, false);
  const bridgeTable = role(bridge, "table", "Liquidity bridge");
  await image.waitFor();
  assert.equal(await bridgeTable.count(), 0);
  await click(bridge, "Expand Liquidity bridge");
  await role(bridgeTable, "cell", "-450").waitFor();
  await image.waitFor();
  await assertNoOverflow(bridge, `Liquidity bridge ${tag}`);
  await assertClean(main, `Liquidity ${tag}`);
  await shot(`expand-${tag}.png`);
  await click(bridge, "Collapse Liquidity bridge");
  assert.equal(await bridgeTable.count(), 0);
  await goto(`${report}#overview`);
  const stage = role(page, "group", "Filter module views by stage");
  await stage.waitFor();
  await assertPill(stage.locator('[aria-pressed="true"]'), `overview ${tag}`);
  if (theme === "light" && width === 1440) {
    await page.emulateMedia({ media: "print" });
    await assertPill(page.locator('.cs-rail-item[aria-current="page"]').first(), "rail");
    await page.emulateMedia({ media: "screen" });
  }
  await assertClean(main, `Overview ${tag}`);
  await goto(`${report}#forecast`);
  await click(page, "Calculated model");
  const grid = role(page, "table", "Forecast grid");
  await role(grid, "columnheader", "Δ").waitFor();
  await assertClean(main, `Forecast ${tag}`);
  await assertNoOverflow(main, `Forecast ${tag}`);
  await shot(`forecast-${tag}.png`);
  await page.route(/\/connected\/(?:coverage\/|screens|watchlists)/u, (route) => {
    const pathname = new URL(route.request().url()).pathname;
    assert.ok(covReplies[pathname], `Unexpected coverage API: ${pathname}`);
    return route.fulfill({ json: covReplies[pathname] });
  });
  await goto("/coverage");
  await role(page, "heading", "Coverage").waitFor();
  await click(page, "Charts & compare");
  await click(page, "Scatter & Curves", "tab");
  const scatter = role(page, "tabpanel", "Scatter & Curves");
  await role(scatter, "combobox", "X axis").selectOption("rec.credit_score");
  await role(scatter, "checkbox", "Show OLS fit").check();
  await role(scatter, "button", /OLS fit Trace$/u, false).waitFor();
  await assertClean(main, `Scatter ${tag}`);
  await click(page, "Side-by-Side Compare", "tab");
  const cmp = role(page, "tabpanel", "Side-by-Side Compare");
  for (const id of ["issuer-1", "issuer-2"]) {
    await role(cmp, "combobox", "Add entity").selectOption(id);
  }
  const cmpTbl = role(cmp, "table", "Side-by-side comparison");
  const scoreRow = cmpTbl.getByRole("row").filter({ has: role(page, "rowheader", "Credit score") });
  await scoreRow.getByText(/Δ vs Benchmark/u).waitFor();
  await assertClean(main, `Compare ${tag}`);
  await click(scoreRow, "Delta Trace");
  await scoreRow.getByText(/2\s*−\s*1\s*=\s*1/u).waitFor();
  await click(page, "Credit risk");
  const risk = role(page, "region", "Credit risk workspace");
  await risk.waitFor();
  await assertClean(main, `Credit risk ${tag}`);
  const recGrp = role(risk, "group", "Recovery scenario", false);
  await assertPill(recGrp.locator('[aria-pressed="true"]'), `recovery pill ${tag}`);
  for (const [name, table, value] of [
    ["Base → Downside", "Downside scenario breakdown", "+1.50x"],
    ["Recovery by scenario", "Recovery scenario breakdown", "2L Notes"],
  ]) {
    const card = role(risk, "region", name);
    await click(card, `Expand ${name}`);
    await role(card, "table", table).getByText(value).waitFor();
    await role(card, "button", `Collapse ${name}`).waitFor();
    await assertNoOverflow(card, `${name} ${tag}`);
    await assertClean(main, `Expanded ${name} ${tag}`);
  }
  await shot(`coverage-${tag}.png`);
  if (width === 1440) {
    const card = role(risk, "region", "Recovery by scenario");
    const breakdown = role(card, "table", "Recovery scenario breakdown");
    await page.setViewportSize({ width: 1024, height: 900 });
    await role(risk, "region", "Base → Downside").and(page.locator(".col-span-12")).waitFor();
    await role(card, "button", "Collapse Recovery by scenario").waitFor();
    await breakdown.waitFor();
    await assertNoOverflow(card, "Resized recovery card");
    await page.keyboard.press("Escape");
    await breakdown.waitFor({ state: "hidden" });
    await role(card, "button", "Expand Recovery by scenario").waitFor();
  }
  await role(risk, "button", "Open details for Issuer 1").first().click();
  const insp = role(page, "dialog", "Issuer inspector");
  for (const t of ["Composite rating", "3.25x"]) {
    await insp.getByText(t, { exact: true }).waitFor();
  }
  await assertClean(insp, `Inspector ${tag}`);
  await click(insp, "Trace for Key credit ratios");
  const trace = role(page, "dialog", "Trace");
  for (const t of ["computed", "stated"]) {
    await trace.getByText(t, { exact: true }).waitFor();
  }
  assert.deepEqual(errors, []);
  return { theme, width, screenshots: 3 };
}

export async function checkDesignGrillS6b(ctx) {
  const results = [];
  for (const theme of ["light", "dim", "dark"]) {
    for (const width of [1440, 1280, 1024]) {
      const page = await ctx.context.newPage();
      try {
        page.setDefaultTimeout(10000);
        results.push(await checkCase(page, { ...ctx, theme, width }));
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
