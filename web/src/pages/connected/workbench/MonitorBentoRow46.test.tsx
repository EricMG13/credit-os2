import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MonitorLens } from "./MonitorLens";
import type { QueryPayload } from "./workbenchTypes";

afterEach(cleanup);
const cv = (v: string, unit: string, ck?: string[] | null) => ({ value: v, unit, cohort_key: ck });
const grain = (unit: string, period = "2025-Q4") => ["FY", period, "consolidated", unit, "USD"];
const cp = (l: string, m: string, u0 = "%", k?: string[], lu = "x") => ({
  ratio: {
    net_debt_to_ebitda: cv(l, lu, grain("multiple")),
    ebitda_margin: cv(m, u0, k ?? grain("percent")),
  },
});
const rv1 = { mid_3y_dm: "310", mid_ytm: "7.5", Δ1M: "1.5" };
const rv2 = { mid_3y_dm: "340", mid_ytm: "8.0", Δ1W: "0.5", Δ1M: "-2.5", ΔYTD: "-3.0" };
const [T1, E, D, u] = ["Technology", "Energy", "Delivered", undefined];
const fc = cp("0", "0.1405", "fraction");
const u1 = { composite: "BB", rv: rv1, currency: "USD", cp1: cp("3", "20") };
const u2 = { composite: "BB", rv: rv1, currency: "EUR", cp1: cp("3", "20", "%", u, "%") };
const rc = { bottomLine: "U." };
const sd1 = { dm1W: "5", dm1M: "-25", oas1M: "12", dmSinceAsOf: "18" };
const sd2 = { dm1W: "10", oas1M: "-40", gapReason: "No RV" };
const bp = { name: "BP", runAsOf: "2026-11-15", runChanges: rc, storedDeltas: sd1 };
const sf = { name: "SmallFirst", runAsOf: "2026-11-10", runChanges: rc, storedDeltas: sd2 };
const mr = (s: string, rv?: object, x?: object) => {
  const [key = "", s1, rs, composite, rk, l] = s.split("|");
  const l1 = s1 === "T" ? T1 : E;
  const b = { key, name: `I ${key}`, runState: rs || D, composite };
  const e = { runSector: s1 === "T" ? "TechRun" : l1, taxonomy: { l1 } };
  const cp1 = l ? cp(l, rv ? "24" : "20") : u;
  return { ...b, ...e, ratingRank: rk ? Number(rk) : u, rv, cp1, ...x };
};
const m3 = (p: string, fn: (i: number) => object) =>
  [1, 2, 3].map((i) => ({ key: p + String(i), ...fn(i) }));
const rows = [
  mr("t1|T||B+|14|3", rv1, { runChanges: { bottomLine: "CP-8: Leverage fell." } }),
  mr("t2|T||B *+||4", rv2, { name: "Tech Two" }),
  mr("t3|T|Partial|C|21|5", { mid_3y_dm: "400", mid_ytm: "9.0", Δ1M: "0.2" }),
  mr("e1|E||SD|22|6", u, bp),
  mr("e2|E||D|23|7", u, sf),
  mr("e3|E|Unverified|B|15|9.9", u, { name: "Bad", storedDeltas: { dm1M: "-999" } }),
  mr("e4|E|Test preview|B|15|9.9"),
  mr("n1|E||NR", u, { name: "YtdOnly", storedDeltas: { dmYtd: "500" } }),
  ...m3("f", () => ({ taxonomy: { l1: "Frac" }, rv: { Δ1M: "-2" }, cp1: fc })),
  ...m3("m", (i) => ({
    taxonomy: { l1: "Mixed" },
    cp1: cp("0", "12", "%", grain("percent", `202${String(i)}-Q4`)),
  })),
  ...m3("u", (i) => (i - 3 ? u1 : u2)),
];
type SR = string | RegExp;
const reg = (n: string) => within(screen.getByRole("region", { name: n }));
type R = ReturnType<typeof reg>;
const vis = (r: R, ...ts: SR[]) => ts.map((t) => expect(r.getByText(t)).toBeVisible());
const non = (r: R, ...ts: SR[]) => ts.map((t) => expect(r.queryByText(t)).not.toBeInTheDocument());
const tc = (e: Element | null, s: SR) => expect(e).toHaveTextContent(s);
const qb = (r: R, n: SR) => expect(r.queryByRole("button", { name: n })).not.toBeInTheDocument();
const exp = (r: R, n: string) =>
  expect(r.getByRole("button", { name: `Expand ${n}` })).toBeVisible();
const go = (r: R, role: "button" | "tab", n: SR, ...ts: SR[]) => {
  fireEvent.click(r.getByRole(role, { name: n }));
  vis(r, ...ts);
};
const z = <V,>(s: string, v: V) => Object.fromEntries(s.split(" ").map((k) => [k, v]));
const tr0 = { ...z("upgrades unchanged matched", 0), downgrades: 3, total: 3 };
const tr1 = { priorMedianRank: 15, latestMedianRank: 16, gapReason: "No RV snapshot" };
const tr = (o?: object) => ({ ...tr0, ...tr1, ...o });
const mA = { rated: 7, medianRank: 21, cappedCount: 0, medianDm: null, medianChange: null };
const mB = z("hasCovenants hasDownside rvLoaded", false);
const m0 = { ...mA, ...mB, ...z("outlooks runStates recommendations", {}) };
const x0 = { unverified: 1, preview: 1, missing: 0 };
const d0 = { signalState: "ok", signalStories: {}, excludedCounts: x0 };
const bA = { showRec: false, canStart: false, activeCell: null, onSelectCell: () => {} };
const mkLens =
  (onIssuer: () => void) =>
  (r: unknown[], mon?: object, pS: unknown = null, periodKey: string | null = null) => {
    const q = { ...d0, rows: r, totalCount: r.length, portfolioSummary: pS };
    return (
      <MonitorLens
        {...{ ...bA, onIssuer, periodKey }}
        heatmapRows={r as QueryPayload["rows"]}
        data={{ ...q, monitor: { ...m0, ...mon } } as unknown as QueryPayload}
        children={<span />}
      />
    );
  };
it("renders Row 4 & Row 6 cards in MonitorLens with all Fix Round 1 analytics and guards", () => {
  const onIssuer = vi.fn();
  const lens = mkLens(onIssuer);
  const d = (i: number) => `2026-1${String(i)}-01`;
  const w = [21.6, 22, 23];
  const pts = [15, 15, 16].map((medianRank, i) => ({ date: d(i), medianRank, weightedRank: w[i] }));
  const wA = { matched: 3, priorMedianRank: null, gapReason: "No prior", window: "3M" };
  const wB = { portfolioWeightedPriorRank: 21.6, portfolioWeightedLatestRank: 23 };
  const wTr = tr({ ...wA, ...wB, trendPoints: pts });
  const cc = { compliant: 1, ...z("watch breached unknown", 0) };
  const fA = { matchedPositions: 1, weightLabel: "%", complianceCounts: cc };
  const fund = { ...fA, ...z("limits uncoveredHoldings", []) };
  const idx = [{ indexName: "US HY", currency: "USD", avgPrice: "98.5", ytm: "7.2", dm3y: "350" }];
  const m1A = { rvLoaded: true, medianDm: "340", medianChange: "0.2" };
  const m1 = { ...m1A, indexStatistics: idx, ratingTransitions: wTr };
  const { rerender, container } = render(lens(rows, m1, fund));
  const [sec, rat] = [reg("Sector fundamentals"), reg("Ratings & index")];
  const li = (t: string) => reg("Sector fundamentals").getByText(t).closest("li");
  const goTab = (n: string, ...ts: SR[]) => {
    go(rat, "tab", n, ...ts);
    qb(rat, /Expand/);
  };
  const rr = (n: RegExp, t: string) => tc(rat.getByRole("row", { name: n }), t);
  exp(sec, "Sector fundamentals");
  tc(li(T1), /4\.00x.*n = 3/);
  non(sec, /computed/i);
  tc(li(E), /–.*n = 2 \(< 3\)/);
  expect(li("Frac")?.querySelector(".w-0")).not.toBeNull();
  go(sec, "button", /EBITDA/, "24.0%", "14.1%");
  tc(li("Mixed"), "–");
  go(sec, "button", /Market Δ1M/, "0.2 pts");
  expect(container.querySelector(".bg-chart-4")).not.toBeNull();
  expect(container.querySelector(".bg-error-mark")).toBeNull();
  exp(rat, "Ratings & index");
  vis(rat, "C", "SD/RD", "D", "NR");
  tc(rat.getByText("B").parentElement, "B1");
  go(rat, "tab", "Transitions", "Portfolio-weighted rating: SD/RD → D", "No prior");
  non(rat, /computed/i);
  exp(rat, "Ratings & index");
  const trend = rat.getByRole("img", { name: "Composite rating trend" });
  expect(trend).toBeVisible();
  expect(rat.getByText("Median", { selector: "li" })).toBeVisible();
  expect(rat.getByText("Portfolio-weighted", { selector: "li" })).toBeVisible();
  const lines = trend.querySelectorAll("path");
  expect(lines).toHaveLength(2);
  expect(lines[0]).not.toHaveAttribute("stroke-dasharray");
  expect(lines[1]).toHaveAttribute("stroke-dasharray", "4 3");
  expect(trend).toHaveTextContent(/2026-10-01.*2026-12-01/);
  go(rat, "button", "1M");
  expect(rat.queryByRole("img", { name: "Composite rating trend" })).toBeNull();
  qb(rat, /Expand/);
  goTab("Rating medians");
  rr(/CCC and below/, "6.00x");
  rr(/^B\b/, "B2–––––");
  rr(/^BB\b/, "BB3–––––");
  goTab("Index Statistics");
  tc(rat.getByRole("table", { name: "Index statistics" }), "US HY");
  const mEl = screen.getByRole("region", { name: "Biggest movers" });
  const [mov, sig] = [within(mEl), screen.getByRole("region", { name: "Scoped Signal" })];
  qb(mov, /Expand/);
  vis(mov, "(2.5 pts)");
  expect(sig).toHaveClass("@[1004px]:col-span-6");
  expect(sig.parentElement).toBe(mEl.parentElement);
  go(mov, "button", /Stored Spread/);
  non(mov, "YtdOnly", "Bad");
  tc(mov.getAllByRole("row")[1] ?? null, "SmallFirst");
  expect(mov.getByRole("button", { name: "Open details for BP" })).toHaveClass("min-w-8");
  go(mov, "button", /Published Run/, "Changes since the last run: Leverage fell.");
  vis(mov, "18bps (2026-11-15)", "No RV (2026-11-10)");
  non(mov, /computed/i);
  non(mov, /\bCP-8\b/);
  go(mov, "button", /Workbook Price/);
  const t2 = mov.getByRole("button", { name: "Open details for Tech Two" });
  expect(t2).toHaveClass("min-w-8");
  fireEvent.click(t2);
  expect(onIssuer).toHaveBeenCalledWith("t2", expect.anything());
  rerender(lens(rows.slice(0, 3), { ratingTransitions: tr() }));
  qb(sec, /Market Δ1M/);
  vis(sec, /Grouped by run sector/);
  tc(li("TechRun"), "4.00x");
  goTab("Transitions", "No RV snapshot");
  go(rat, "tab", "Index Statistics", /Index quotes unavailable/);
  go(mov, "button", /Stored Spread/, "Stored RV history is unavailable");
  rerender(lens([{ key: "empty", taxonomy: { l1: "Tech" }, composite: "B" }], { rvLoaded: true }));
  expect(screen.queryByRole("region", { name: "Sector fundamentals" })).toBeNull();
  go(rat, "tab", "Transitions", "Stored RV history is unavailable");
  const [fk, fp] = ["FY,2024-Q4,reported,multiple,USD".split(","), "FY:2024-Q4"];
  const dm = (i: number) => ({ mid_3y_dm: String(330 + i * 10), currency: i < 3 ? "USD" : u });
  const rt = (i: number) => ({ [fp]: { net_debt_to_ebitda: cv("4", "x", i < 3 ? fk : null) } });
  const bR = m3("b", (i) => ({ composite: "B", rv: dm(i) }));
  const kR = m3("k", (i) => ({ taxonomy: { l1: T1 }, currency: "USD", ratios: rt(i) }));
  rerender(lens([...bR, ...kR], { rvLoaded: true }, null, fp));
  go(reg("Sector fundamentals"), "button", /Net Leverage/);
  tc(li(T1), /^Technology–n = 2 \(< 3\)$/);
  go(rat, "tab", "Index Statistics", "No Index Statistics supplied in the loaded RV Book");
  goTab("Rating medians");
  rr(/^B\b/, "B3–––––");
  non(rat, /350/);
});

it("keeps retention availability separate and changes the comparison with the window", () => {
  const lens = mkLens(vi.fn());
  const { rerender } = render(
    lens(rows, { rvLoaded: true, ratingTransitions: { historyRetained: true, snapshotCount: 1 } }),
  );
  const ratings = reg("Ratings & index");
  const movers = reg("Biggest movers");
  go(ratings, "tab", "Transitions", "No stored RV history yet");
  go(movers, "button", "Stored Spread Movers", "No stored RV history yet");

  rerender(
    lens(rows, { rvLoaded: true, ratingTransitions: { historyRetained: false, snapshotCount: 3 } }),
  );
  vis(ratings, "Retain RV history is off");
  vis(movers, "Retain RV history is off");

  const prior = {
    ...tr(),
    hasComparison: true,
    matched: 3,
    gapReason: null,
    priorMedianLabel: "B2",
    latestMedianLabel: "B3",
  };
  const history = {
    historyRetained: true,
    snapshotCount: 3,
    windows: {
      "3M": { ...prior, downgrades: 3 },
      "1M": { ...prior, downgrades: 0, unchanged: 3, priorMedianLabel: "B3" },
    },
  };
  rerender(lens(rows, { rvLoaded: true, ratingTransitions: history }));
  vis(ratings, /3 downgrades/, "Median composite rating: B2 → B3");
  go(ratings, "button", "1M", /3 unchanged/, "Median composite rating: B3 → B3");
});

it("uses a median for three comparable B issuers and withholds thin or mixed cohorts", () => {
  // U13-R01 synthetic fixture. The desk answer is 3.00x (the mean would be 5.00x).
  const lens = mkLens(vi.fn());
  const comparable = ["2", "3", "10"].map((value, i) => mr(`b${String(i)}|T||B|15|${value}`));
  const { rerender } = render(lens(comparable));
  const ratings = reg("Ratings & index");
  go(ratings, "tab", "Rating medians");
  const bucketRow = () => {
    const table = ratings.getByRole("table", { name: "Rating medians" });
    return within(table).getByRole("row", { name: /^B\b/ });
  };
  tc(bucketRow(), "B33.00x");
  rerender(lens(comparable.slice(0, 2)));
  tc(bucketRow(), "B2–––––");
  const mixed = ["2", "3", "10"].map((value, i) => ({
    ...comparable[i],
    cp1: {
      ratio: { net_debt_to_ebitda: cv(value, "x", grain("multiple", `202${String(i + 3)}-Q4`)) },
    },
  }));
  rerender(lens(mixed));
  tc(bucketRow(), "B3–––––");
});

it("centers a flat rating chart and breaks its line across a missing period", () => {
  // U13-R02 synthetic fixture, with three BB- observations in the 3M window.
  const lens = mkLens(vi.fn());
  const points = ["09-30", "10-31", "11-30"].map((date) => ({
    date: `2026-${date}`,
    medianRank: 13,
  }));
  const flat = { ...tr(), hasComparison: true, window: "3M", trendPoints: points };
  const { rerender } = render(lens(rows, { ratingTransitions: flat }));
  const ratings = reg("Ratings & index");
  go(ratings, "tab", "Transitions");
  fireEvent.click(ratings.getByRole("button", { name: "Expand Ratings & index" }));
  const chart = ratings.getByRole("img", { name: "Composite rating trend" });
  expect(within(chart).getAllByText("BB-")).toHaveLength(1);
  expect(chart.querySelector("path")).toHaveAttribute("d", "M42.0,53.0 L182.3,53.0 L318.0,53.0");
  const trendPoints = points.map((point, i) => ({ ...point, medianRank: i === 1 ? null : 13 }));
  const window = { ...flat, trendPoints };
  const ratingTransitions = { historyRetained: true, windows: { "3M": window } };
  rerender(lens(rows, { ratingTransitions }));
  const broken = ratings.getByRole("img", { name: "Composite rating trend" }).querySelector("path");
  expect(broken).toHaveAttribute(
    "d",
    expect.stringMatching(/^M42\.0,53\.0[^L]* M318\.0,53\.0[^L]*$/),
  );
});

it("identifies index quotes and units and distinguishes both empty states", () => {
  const lens = mkLens(vi.fn());
  const indexStatistics = [
    { indexName: "US HY", currency: "USD", avgPrice: "98.5", ytm: "7.2", dm3y: "350" },
  ];
  const { rerender } = render(lens(rows, { rvLoaded: true, indexStatistics }));
  const ratings = reg("Ratings & index");
  go(ratings, "tab", "Index Statistics");
  tc(ratings.getByRole("table", { name: "Index statistics" }), /US HY.*USD.*98\.5.*7\.2%.*350bps/);
  const indexCaption = ratings.getByText(/Index quotes/);
  expect(indexCaption).toHaveTextContent(/percent|%/);
  expect(indexCaption).toHaveTextContent(/basis points|bps/);
  expect(ratings.getByRole("tabpanel", { name: "Index Statistics" })).not.toHaveTextContent(
    /composite|median/i,
  );
  expect(ratings.queryByText(/Composite scale/)).toBeNull();
  rerender(lens(rows, { rvLoaded: true }));
  vis(ratings, "No Index Statistics supplied in the loaded RV Book");
  rerender(lens(rows));
  expect(ratings.getByText(/Index quotes unavailable/)).toBeVisible();
});

it("draws signed sector medians proportionally from a shared zero", () => {
  // U13-M03 synthetic USD cohorts; all three observations per sector match on basis.
  const sectors = [
    ["Positive", "+4", "50%", "50%"],
    ["Negative", "-2", "25%", "25%"],
    ["Small", "+0.05", "50%", "0.625%"],
    ["Zero", "0", "", "0%"],
  ] as const;
  const marketRows = sectors.flatMap(([sector, value]) =>
    m3(sector, () => ({
      runState: "Delivered",
      taxonomy: { l1: sector },
      currency: "USD",
      rv: { Δ1M: value },
      cp1: cp("4", "20"),
    })),
  );
  const lens = mkLens(vi.fn());
  render(lens(marketRows, { rvLoaded: true }));
  const panel = reg("Sector fundamentals");
  go(panel, "button", /Market Δ1M/);
  for (const [sector, , left, width] of sectors) {
    const track = panel.getByText(sector).parentElement?.querySelector("[aria-hidden=true]");
    const fill = track?.querySelector<HTMLElement>("span[style*='width']");
    expect(fill?.style.width).toBe(width);
    if (left) expect(fill?.style.left).toBe(left);
  }
  expect(panel.getByText("Zero", { selector: "li > span:first-child" })).toBeVisible();
  expect(panel.getByText("Zero baseline")).toBeVisible();
  go(panel, "button", /EBITDA/);
  expect(panel.getAllByText(/EBITDA Margin/i)).toHaveLength(1);
});

it("ranks largest absolute price and spread changes and names the published DM basis", () => {
  const lens = mkLens(vi.fn());
  render(lens(rows, { rvLoaded: true }));
  const movers = reg("Biggest movers");
  const price = within(movers.getByRole("table", { name: "Workbook Price Movers" }));
  for (const name of ["Δ1W (pts)", "Δ1M (pts)", "ΔYTD (pts)"]) {
    expect(price.getByRole("columnheader", { name })).toBeVisible();
  }
  const [first] = price.getAllByRole("row").slice(1);
  expect(first).toHaveTextContent(/Tech Two.*\(2\.5 pts\).*\(3\.0 pts\)/);
  expect(price.getByText("I t1").closest("tr")).toHaveTextContent("1.5 pts");

  go(movers, "button", "Stored Spread Movers");
  const spread = within(movers.getByRole("table", { name: "Stored Spread Movers" }));
  for (const name of ["Δ DM 1W (bps)", "Δ DM 1M (bps)", "Δ OAS 1M (bps)"]) {
    expect(spread.getByRole("columnheader", { name })).toBeVisible();
  }
  const [topSpread, nextSpread] = spread.getAllByRole("row").slice(1);
  expect(topSpread).toHaveTextContent(/SmallFirst.*\(40bps\)/);
  expect(nextSpread).toHaveTextContent(/BP.*\(25bps\)/);
  non(spread, "YtdOnly", "Bad");

  go(movers, "button", "Published Run Changes");
  vis(movers, "18bps (2026-11-15)", "No RV (2026-11-10)");
  expect(
    movers.getByRole("columnheader", { name: "DM change since run date (bps)" }),
  ).toBeVisible();
});
