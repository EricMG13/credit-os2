import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { MonitorMoversCard } from "./MonitorMoversCard";
import { MonitorRatingTabbedCard } from "./MonitorRatingTabbedCard";
import { MonitorSectorChartCard } from "./MonitorSectorChartCard";
import type { QueryPayload, QueryRow } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const c = (value: string, unit: string) => ({
  metric: unit,
  period_label: "FY24",
  unit,
  value,
  origin: "computed" as const,
  cohort_key: null,
  note: null,
  gap_reason: null,
});
const rvs: Record<string, QueryRow["rv"]> = {
  t1: { mid_3y_dm: "310", mid_ytm: "7.5", Δ1M: "1.5" },
  t2: { mid_3y_dm: "340", mid_ytm: "8.0", Δ1W: "0.5", Δ1M: "-2.5", ΔYTD: "-3.0" },
  t3: { mid_3y_dm: "400", mid_ytm: "9.0", Δ1M: "0.2" },
};
const [T, E, D] = ["Technology", "Energy", "Delivered"] as const;
const specs: readonly [string, string, string, string, number?, string?][] = [
  ["t1", D, T, "B+", 14, "3.0"],
  ["t2", D, T, "B", 15, "4.0"],
  ["t3", "Partial", T, "C", 21, "5.0"],
  ["e1", D, E, "SD", 22, "6.0"],
  ["e2", D, E, "D", 23, "7.0"],
  ["e3", "Unverified", E, "B", 15, "9.9"],
  ["e4", "Test preview", E, "B", 15, "9.9"],
  ["n1", D, E, "NR"],
];
const rows: QueryRow[] = specs.map(([k, st, l1, comp, rk, lev = ""]) => ({
  key: k,
  name: k === "t2" ? "Tech Two" : `Issuer ${k}`,
  runState: st,
  runSector: l1 === T ? "TechRun" : l1,
  taxonomy: { l1 },
  composite: comp,
  ratingRank: rk,
  rv: rvs[k],
  ...(k === "t1" ? { runChanges: { bottomLine: "CP-8: Leverage fell." } } : {}),
  cp1: lev
    ? {
        ratio: { net_debt_to_ebitda: c(lev, "x"), ebitda_margin: c(rvs[k] ? "24.0" : "20.0", "%") },
        ratios: {},
      }
    : undefined,
}));
const mon = {
  ...Object.fromEntries("hasCovenants hasDownside rvLoaded".split(" ").map((k) => [k, false])),
  ...Object.fromEntries("outlooks runStates recommendations".split(" ").map((k) => [k, {}])),
  rated: 7,
  medianRank: 21,
  cappedCount: 0,
  medianDm: null,
  medianChange: null,
} as NonNullable<QueryPayload["monitor"]>;
const noop = () => {};
const props = { rows, periodKey: null, expanded: false, onToggleExpand: noop };
const reg = (n: string) => within(screen.getByRole("region", { name: n }));
const clk = (
  r: { getByRole: typeof screen.getByRole },
  role: "button" | "tab",
  n: string | RegExp,
) => fireEvent.click(r.getByRole(role, { name: n }));

it("computes n >= 3 sector medians, excludes Unverified/Test preview, and handles rvLoaded=false", () => {
  const { rerender } = render(<MonitorSectorChartCard {...props} rvLoaded />);
  const card = reg("Sector fundamentals");
  expect(card.getByRole("button", { name: "Expand Sector fundamentals" })).toBeVisible();
  expect(card.getByText("Technology").closest("li")).toHaveTextContent(/4\.00x.*computed.*n = 3/);
  expect(card.getByText("Energy").closest("li")).toHaveTextContent(/–.*n = 2 \(< 3\)/);
  clk(card, "button", "Median EBITDA Margin (%)");
  expect(card.getByText("24.0%")).toBeVisible();
  clk(card, "button", "Market Δ1M Price (pts)");
  expect(card.getByText("0.2 pts")).toBeVisible();
  rerender(<MonitorSectorChartCard {...props} rvLoaded={false} />);
  expect(card.queryByRole("button", { name: "Market Δ1M Price (pts)" })).toBeNull();
  expect(card.getByText(/RV Book not loaded — grouped by run sector/)).toBeVisible();
  expect(card.getByText("TechRun").closest("li")).toHaveTextContent("4.00x");
});

it("gates Expand on chart vs table tabs (D253), draws 1..23 histogram, and shows honest transitions gap", () => {
  const { rerender } = render(
    <MonitorRatingTabbedCard {...props} monitor={mon} rvLoaded={false} />,
  );
  const card = reg("Ratings & index");
  expect(card.getByRole("button", { name: "Expand Ratings & index" })).toBeVisible();
  for (const l of ["C", "SD/RD", "D", "NR"]) expect(card.getByText(l)).toBeVisible();
  clk(card, "tab", "Transitions");
  expect(card.getByRole("button", { name: "Expand Ratings & index" })).toBeVisible();
  expect(card.getByText("Retain RV history is off — no stored rating history")).toBeVisible();
  clk(card, "tab", "Rating Averages");
  expect(card.queryByRole("button", { name: /Expand/ })).toBeNull();
  const avg = within(card.getByRole("table", { name: "Dynamic rating averages" }));
  expect(avg.getByRole("row", { name: /CCC and below/ })).toHaveTextContent("6.00x");
  expect(avg.getByRole("row", { name: /^B\b/ })).not.toHaveTextContent("9.90x");
  expect(avg.getByRole("row", { name: /^B\b/ })).toHaveTextContent("–");
  clk(card, "tab", "Index Stats");
  expect(card.queryByRole("button", { name: /Expand/ })).toBeNull();
  expect(card.getByText("RV Book not loaded")).toBeVisible();
  const ratingTransitions = {
    upgrades: 0,
    downgrades: 3,
    unchanged: 0,
    matched: 3,
    total: 3,
    priorMedianRank: 15,
    latestMedianRank: 16,
  };
  const indexStatistics = [
    { indexName: "US HY", currency: "USD", avgPrice: "98.5", ytm: "7.2", dm3y: "350" },
  ];
  rerender(
    <MonitorRatingTabbedCard
      {...props}
      rvLoaded
      monitor={{ ...mon, rvLoaded: true, ratingTransitions, indexStatistics }}
    />,
  );
  expect(card.getByRole("table", { name: "Index statistics" })).toHaveTextContent("US HY");
  clk(card, "tab", "Transitions");
  expect(card.getByText(/0 upgrades · 3 downgrades · 0 unchanged/)).toBeVisible();
  expect(card.getByText(/Median composite rating:/).closest("p")).toHaveTextContent("B → B-");
});

it("renders MonitorMoversCard in Row 6 beside ScopedSignalStrip, switches modes, and opens IssuerInspector", async () => {
  const e: string[] = [];
  const z = Object.fromEntries(
    "runStates runSectors ratingBuckets pathways currencies periods portfolios recReferences watchlists l2 l3 subGroup deskGroup"
      .split(" ")
      .map((k) => [k, e]),
  );
  const res = (data: unknown) =>
    Promise.resolve(
      Response.json({ schemaVersion: 2, snapshotRevision: "rev", warnings: e, data }),
    );
  const meta = {
    ...z,
    totalCount: rows.length,
    rvLoaded: true,
    signalState: "ok",
    taxonomy: { l1: ["Technology", "Energy"], ...z },
  };
  const query = {
    rows,
    totalCount: rows.length,
    portfolioSummary: null,
    signalState: "ok",
    signalStories: {},
    excludedCounts: { unverified: 1, preview: 1, missing: 0 },
    monitor: { ...mon, rvLoaded: true, medianDm: "340", medianChange: "0.2" },
  };
  vi.stubGlobal("fetch", (u: string) =>
    res(u.endsWith("/meta") ? meta : u.includes("/issuer/") ? rows[1] : query),
  );
  render(<CoverageWorkbench />);
  const moversEl = await screen.findByRole("region", { name: "Biggest movers" });
  const movers = within(moversEl);
  expect(movers.queryByRole("button", { name: /Expand/ })).toBeNull();
  expect(movers.getByText(/Largest Price Gains \/ Declines/)).toBeVisible();
  expect(movers.getByText("(2.5 pts)")).toBeVisible();
  const signal = screen.getByRole("region", { name: "Scoped Signal" });
  expect(signal).toHaveClass("min-[1280px]:col-span-6");
  expect(signal.parentElement).toBe(moversEl.parentElement);
  clk(movers, "button", "Stored Spread Movers");
  expect(movers.getByText(/No stored RV history/)).toBeVisible();
  clk(movers, "button", "Published Run Changes");
  expect(movers.getByText("Changes since the last run: Leverage fell.")).toBeVisible();
  expect(movers.queryByText(/\bCP-8\b/)).toBeNull();
  clk(movers, "button", "Workbook Price Movers");
  clk(movers, "button", "Tech Two");
  expect(await screen.findByRole("dialog", { name: "Issuer inspector" })).toBeVisible();
});

const rowsEl = (sRow: QueryRow) => <MonitorMoversCard rows={[sRow]} rvLoaded fullWidth={false} />;
it("displays stored spread movers when history deltas exist", () => {
  render(rowsEl({ key: "s1", name: "Spread Co", storedDeltas: { dm1M: "-25", oas1M: "12" } }));
  const card = reg("Biggest movers");
  clk(card, "button", "Stored Spread Movers");
  for (const t of ["computed from stored RV history", "(25bps)", "12bps"])
    expect(card.getByText(t)).toBeVisible();
});
