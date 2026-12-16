import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { build } from "vite";

const web = path.resolve(import.meta.dirname, "..");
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
const fixtureEntry = `
import { createRoot } from "react-dom/client";
import { ChartWithTable } from "./components/chart/ChartWithTable";
import { BentoCard, BentoGrid } from "./components/kit/Bento";
import { MotionRoot } from "./motion/MotionRoot";
import "./index.css";
Promise.all([400, 500, 600].map((w) => document.fonts.load(w + " 14px Geist"))).then(() =>
  createRoot(document.getElementById("root")).render(
    <MotionRoot><main className="p-6"><BentoGrid>
      <BentoCard size="chart" title="Leverage path" expandable>
        <ChartWithTable title="Leverage path"
          chart={<svg viewBox="0 0 120 40" className="h-12 w-full" />}
          table={{ head: ["Year", "Ratio"], rows: [{ label: "FY24A", cells: ["3.50x"] }] }} />
      </BentoCard>
    </BentoGrid></main></MotionRoot>,
  ),
);`;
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
      dumbbells: [
        {
          base_scenario: "s00",
          downside_scenario: "s02",
          metric: "Net leverage (×)",
          base_value: "3.0",
          downside_value: "4.5",
        },
      ],
    },
    recovery: {
      scenarios: {
        Base: {
          scenario: "Base",
          fulcrum_class: "2L Notes",
          classes: [{ class_name: "2L Notes", recovery_pct: "55.0", is_fulcrum: true }],
        },
      },
    },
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

async function buildFixture() {
  const input = path.join(web, "src", "__design-grill-s6b.tsx");
  const { output } = await build({
    root: web,
    configFile: path.join(web, "vite.connected.config.ts"),
    logLevel: "error",
    plugins: [
      {
        name: "dg-s6b",
        resolveId: (id) => (id === input ? input : null),
        load: (id) => (id === input ? fixtureEntry : null),
      },
    ],
    build: { write: false, rollupOptions: { input } },
  });
  const script = output.find((item) => item.type === "chunk" && item.isEntry);
  const css = output.find((item) => item.fileName.endsWith(".css"));
  const html = (await readFile(path.join(web, "connected.html"), "utf8"))
    .replace("./assets/theme-init.js", "/assets/theme-init.js")
    .replace("</head>", `<link rel="stylesheet" href="./${css.fileName}" /></head>`)
    .replace("/src/connected-main.tsx", `./${script.fileName}`);
  return { html, output };
}

async function assertClean(page, locator, label) {
  if (!locator) {
    const px = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    assert.ok(px <= 1, `${label} overflowed by ${px}px`);
    return;
  }
  const visibleText = await locator.evaluate((el) => {
    const prev = [...el.querySelectorAll(".sr-only")].map((n) => [n, n.style.display]);
    for (const [n] of prev) n.style.display = "none";
    try {
      return el.innerText;
    } finally {
      for (const [n, d] of prev) n.style.display = d;
    }
  });
  assert.equal(/\bcomputed\b/iu.test(visibleText), false, `${label} leaked`);
}

async function assertPill(locator, label) {
  const ok = await locator.evaluate((el) => {
    const { borderTopWidth, borderRadius } = getComputedStyle(el);
    return parseFloat(borderTopWidth) > 0 && parseFloat(borderRadius) > 0;
  });
  assert.ok(ok, `${label} needs rounded active border`);
}

async function checkCase(page, { endpoint, run, artifacts, channel, fixture, theme, width }) {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript((value) => localStorage.setItem("credit-os:theme", value), theme);
  const tag = `${theme}-${width}`;
  const shot = (n) => page.screenshot({ path: path.join(artifacts, `${channel}-dg-s6b-${n}`) });
  const goto = (u) => page.goto(new URL(u, endpoint).href);
  await page.route(new URL("/__dg-s6b/**", endpoint).href, (route) => {
    const p = new URL(route.request().url()).pathname;
    if (p === "/__dg-s6b/") return route.fulfill({ contentType: "text/html", body: fixture.html });
    const rel = p.slice(10);
    if (/^fonts\/[A-Za-z-]+\.woff2$/u.test(rel)) {
      return route.fulfill({ path: path.join(web, "public", rel) });
    }
    const a = fixture.output.find((i) => `/__dg-s6b/${i.fileName}` === p);
    assert.ok(a, `Missing fixture asset: ${p}`);
    const type = a.type === "chunk" ? "text/javascript" : "text/css";
    return route.fulfill({ contentType: type, body: a.type === "chunk" ? a.code : a.source });
  });
  await goto("/__dg-s6b/");
  await page.locator(`html[data-theme=${theme}]`).waitFor();
  assert.equal(await role(page, "table", "Leverage path", false).count(), 0);
  await click(page, "Expand Leverage path");
  await role(page, "table", "Leverage path").getByText("3.50x").waitFor();
  await assertClean(page, null, `fixture ${tag}`);
  await shot(`expand-${tag}.png`);
  await click(page, "Collapse Leverage path");
  assert.equal(await role(page, "table", "Leverage path", false).count(), 0);
  await goto(`/report/${encodeURIComponent(run)}#overview`);
  const stage = role(page, "group", "Filter module views by stage");
  await stage.waitFor();
  await assertPill(stage.locator('[aria-pressed="true"]'), `overview ${tag}`);
  if (theme === "light" && width === 1440) {
    await page.emulateMedia({ media: "print" });
    await assertPill(page.locator('.cs-rail-item[aria-current="page"]').first(), "rail");
    await page.emulateMedia({ media: "screen" });
  }
  await goto(`/report/${encodeURIComponent(run)}#forecast`);
  await click(page, "Calculated model");
  const grid = role(page, "table", "Forecast grid");
  await role(grid, "columnheader", "Δ").waitFor();
  for (const loc of [grid.locator("thead"), grid, null]) {
    await assertClean(page, loc, `Forecast ${tag}`);
  }
  await shot(`forecast-${tag}.png`);
  await page.route(/\/connected\/(?:coverage\/|screens|watchlists)/u, (route) => {
    const pathname = new URL(route.request().url()).pathname;
    assert.ok(covReplies[pathname], `Unexpected coverage API: ${pathname}`);
    return route.fulfill({ json: covReplies[pathname] });
  });
  await goto("/coverage");
  await role(page, "heading", "Coverage").waitFor();
  await click(page, "Charts & compare");
  const scatter = role(page, "tabpanel", "Scatter & Curves");
  await role(scatter, "combobox", "X axis").selectOption("rec.credit_score");
  await role(scatter, "checkbox", "Show OLS fit").check();
  await role(scatter, "button", /OLS fit Trace$/u, false).waitFor();
  await assertClean(page, scatter, `Scatter ${tag}`);
  await click(page, "Side-by-Side Compare", "tab");
  const cmp = role(page, "tabpanel", "Side-by-Side Compare");
  for (const id of ["issuer-1", "issuer-2"]) {
    await role(cmp, "combobox", "Add entity").selectOption(id);
  }
  const cmpTbl = role(cmp, "table", "Side-by-side comparison");
  await cmpTbl.getByText(/Δ vs Benchmark/u).first().waitFor();
  await assertClean(page, cmpTbl, `Compare ${tag}`);
  await role(cmpTbl, "button", /Delta Trace$/u, false).first().click();
  await cmpTbl.getByText(/2\s*−\s*1\s*=\s*1/u).waitFor();
  await click(page, "Credit risk");
  const risk = role(page, "region", "Credit risk workspace");
  await risk.waitFor();
  await assertClean(page, risk, `Credit risk ${tag}`);
  const recGrp = role(risk, "group", "Recovery scenario", false);
  await assertPill(recGrp.locator('[aria-pressed="true"]'), `recovery pill ${tag}`);
  for (const [card, table, val] of [
    ["Base → Downside", "Downside scenario breakdown", "+1.50x"],
    ["Recovery by scenario", "Recovery scenario breakdown", "2L Notes"],
  ]) {
    const btn = role(risk, "button", `Expand ${card}`);
    if (width >= 1280 || (await btn.count()) > 0) {
      await btn.click();
      await role(risk, "table", table).getByText(val).waitFor();
    }
  }
  await assertClean(page, null, `coverage ${tag}`);
  await shot(`coverage-${tag}.png`);
  await role(risk, "button", "Open details for Issuer 1").first().click();
  const insp = role(page, "dialog", "Issuer inspector");
  for (const t of ["Composite rating", "3.25x"]) await insp.getByText(t, { exact: true }).waitFor();
  await assertClean(page, insp, `Inspector ${tag}`);
  await click(insp, "Trace");
  const trace = role(page, "dialog", "Trace");
  for (const t of ["computed", "stated"]) await trace.getByText(t, { exact: true }).waitFor();
  assert.deepEqual(errors, []);
  return { theme, width, screenshots: 3 };
}

export async function checkDesignGrillS6b(ctx) {
  const fixture = await buildFixture();
  const results = [];
  for (const theme of ["light", "dim", "dark"]) {
    for (const width of [1440, 1280, 1024]) {
      const page = await ctx.context.newPage();
      try {
        page.setDefaultTimeout(10000);
        results.push(await checkCase(page, { ...ctx, fixture, theme, width }));
      } finally {
        await page.close();
      }
    }
  }
  return results;
}
