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
  expect(rat.getByRole("img", { name: "Composite rating trend" })).toBeVisible();
  go(rat, "button", "1M");
  expect(rat.queryByRole("img", { name: "Composite rating trend" })).toBeNull();
  qb(rat, /Expand/);
  goTab("Rating Averages");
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
  vis(sec, /RV Book not loaded — grouped by run sector/);
  tc(li("TechRun"), "4.00x");
  goTab("Transitions", "No RV snapshot");
  go(rat, "tab", "Index Statistics", "RV Book not loaded");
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
  goTab("Rating Averages");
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
