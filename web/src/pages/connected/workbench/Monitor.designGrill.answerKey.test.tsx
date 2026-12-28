import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { marketTooltip } from "../coverage/coverageMath";
import { measuredAt } from "../report/overview/resize.fixture";
import { click, envelope, mountWorkbench } from "./invariantFixture";
import { MonitorRatingTabbedCard } from "./MonitorRatingTabbedCard";
import { MonitorScorecardCard } from "./MonitorScorecardCard";
import { MonitorSectorChartCard, readRatio, rowCcy } from "./MonitorSectorChartCard";
import { WorkbenchBentoRow } from "./WorkbenchBentoCard";
import type { MonitorSector, QueryPayload, QueryRow, TypedCell } from "./workbenchTypes";

const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const labels = "Scale|Market position|Leverage|Free cash flow|Liquidity|Interest cover|Technology";
const lev = (value: string): TypedCell => ({
  ...{ metric: "net_debt_to_ebitda", period_label: "FY2025", unit: "x", value },
  ...{ origin: "computed", cohort_key: CK, note: null, gap_reason: null },
});
const rows: QueryRow[] = (
  [
    ["alpha", "Alpha Corp", "6.0", 12, "BB", 2, 1, "Strong OW", [1, 2, 3, 4, 1, 4, 1]],
    ["beta", "Beta Labs", "5.0", 13, "BB-", 2, 1, "Modest OW", [1, 2, 3, 5, 2, 5, 2]],
    ["gamma", "Gamma Tech", "4.0", 14, "B+", 4, 3, "MW", [1, 3, 4, 4, 3, 5, 3]],
    ["delta", "Delta Cloud", "7.0", 15, "B", 4, 3, "MW", [1, 3, 4, 5, null, 4, 2]],
  ] as const
).map(([key, name, v, ratingRank, composite, creditScore, valuationScore, fr, sc]) => ({
  ...{ runState: "Delivered", runSector: "Technology", key, name, ratingRank, composite },
  ...{ creditScore, valuationScore, finalRecommendation: fr },
  cp1: { ratio: { net_debt_to_ebitda: lev(v) } },
  factors: Object.fromEntries(labels.split("|").map((l, i) => [l, sc[i] ?? null])),
}));
const g0: MonitorSector = {
  ...{ sector: "Technology", total: 4 },
  factors: labels.split("|").map((label, i) => ({
    ...{ label, value: ["1", "2.5", "3.5", "4.5", "2", "4.5", "2"][i] ?? null },
    ...{ count: label === "Liquidity" ? 3 : 4, traceId: `tr-${label}` },
  })),
  medians: { net_lev: { value: "5.5", count: 4, traceId: "tr-lev" } },
};
const cohortStats = {
  ...{ min: "4.0", q1: "4.0", median: "5.0", q3: "6.0", max: "7.0" },
  ...{ count: 4, cohort_key: CK, excluded: [] },
};
const pt = (d: string, medianRank: number) => ({ date: `2026-${d}`, medianRank });
const tr = {
  ...{ upgrades: 1, downgrades: 1, unchanged: 2, matched: 4, total: 4 },
  ...{ historyRetained: true, snapshotCount: 3, window: "3M", hasComparison: true },
  ...{ priorMedianRank: 12, latestMedianRank: 13 },
  trendPoints: [pt("09-30", 12), pt("10-31", 13), pt("11-30", 13)],
};
const monitor: NonNullable<QueryPayload["monitor"]> = {
  ...{ rated: 4, cappedCount: 0, medianRank: 13, rvLoaded: true, ratingTransitions: tr },
  ...{ hasCovenants: false, hasDownside: false, medianDm: "0", medianChange: "0" },
  ...{ outlooks: { Stable: 4 }, runStates: { Delivered: 4 } },
  recommendations: { "Strong OW": 1, "Modest OW": 1, MW: 2 },
};
const base = { rows, rvLoaded: true, onToggleExpand: vi.fn(), onTrace: vi.fn() };
const scP = { ...base, groups: [g0] };
const tbl = (name: string) => screen.getByRole("table", { name });
const rowBy = (name: string, rx: RegExp) => within(tbl(name)).getByRole("row", { name: rx });
const factor = (card: Pick<typeof screen, "getByRole">, name: string) => {
  const row = within(card.getByRole("list")).getByText(name).closest("li");
  if (!row) throw new Error(`Missing factor row for ${name}`);
  return row;
};

it("AK-DG18: draws 1–5 dot strip, header count, partial counts, 17 expanded, and M-1", () => {
  const { rerender } = render(<MonitorScorecardCard {...scP} expanded={false} />);
  const card = within(screen.getByRole("region", { name: "Fundamental credit" }));
  for (const t of ["Sector means (n ≥ 3) · 1 Strong → 5 Weak", "n = 4", "3 / 4"])
    expect(card.getByText(t)).toBeVisible();
  for (const q of [/computed/i, "4 / 4"]) expect(card.queryByText(q)).toBeNull();
  const exp = card.getByRole("button", { name: "Expand Fundamental credit" });
  expect(exp).toHaveClass("min-h-8");
  expect(exp.className).not.toMatch(/border-border-control|\bshadow-/);
  expect(card.getAllByRole("listitem")).toHaveLength(6);
  for (const [f, val, left, tone] of [
    ["Scale", "1.00", "0%", "green"],
    ["Market position", "2.50", "37.5%", "grey"],
    ["Leverage", "3.50", "62.5%", "amber"],
    ["Free cash flow", "4.50", "87.5%", "red"],
  ] as const) {
    const row = factor(card, f);
    const dot = row.querySelector<HTMLElement>("[data-score-dot]");
    expect(within(row).getByText(val)).toHaveClass(`text-pastel-${tone}-ink`);
    expect(dot).toHaveClass(`bg-pastel-${tone}-ink`);
    expect(dot?.style.left).toBe(left);
    const trace = within(row).getByRole("button", { name: `Trace for Technology ${f}` });
    expect(trace).toHaveClass("min-h-8");
  }
  rerender(<MonitorScorecardCard {...scP} expanded />);
  expect(card.getByRole("button", { name: /Collapse/ })).toHaveAttribute("aria-expanded", "true");
  expect(card.getAllByRole("listitem")).toHaveLength(17);
  expect(within(factor(card, "Liquidity")).getByText("1–3")).toBeVisible();
  const sTbl = within(tbl("Technology per-issuer factor scores"));
  expect(sTbl.getByRole("rowheader", { name: "Alpha Corp" })).toBeVisible();
  rerender(<MonitorScorecardCard {...base} rows={rows.slice(0, 2)} expanded />);
  expect(within(factor(card, "Scale")).getByText("Range 1")).toBeVisible();
  expect(within(factor(card, "Liquidity")).getByText("Range 1–2")).toBeVisible();
  expect(card.getByText(/Supplied counts and ranges/)).toBeVisible();
  const techOnly = rows.slice(0, 3).map((r) => ({ ...r, factors: { Technology: 2 } }));
  rerender(<MonitorScorecardCard {...base} rows={techOnly} expanded={false} />);
  const technology = within(factor(card, "Technology"));
  for (const t of ["Technology", "2.00"]) expect(technology.getByText(t)).toBeVisible();
});

it("AK-DG19: removes computed/TemperatureDots and expands Monitor card detail", async () => {
  mountWorkbench(rows, { query: { cohortStats, monitor } });
  const summary = await screen.findByRole("table", { name: "Monitor Summary Table" });
  expect(summary.querySelector("[data-temperature]")).toBeNull();
  expect(within(summary).getByText("Cohort median · n = 4")).toBeVisible();
  expect(within(summary).getByText("5.00x", { selector: "tfoot td" })).toBeVisible();
  for (const [l, n] of Object.entries({ At: 1, Above: 2, Below: 1 }))
    expect(within(summary).getAllByLabelText(`${l} cohort median`)).toHaveLength(n);
  click(/Recommendation reference/);
  fireEvent.click(await screen.findByRole("option", { name: "Standing · CLO" }));
  fireEvent.click(await screen.findByRole("button", { name: /Expand Credit Score/ }));
  expect(screen.queryByText(/\bcomputed\b/i)).toBeNull();
  for (const re of [/Alpha Corp.*Beta Labs/, /Strong OW.*Modest OW/])
    expect(within(tbl("Populated cell breakdown")).getByText(re)).toBeVisible();
  click("Expand Sector fundamentals");
  expect(rowBy("Sector dispersion", /Technology/)).toHaveTextContent("Technology44.00x5.50x7.00x");
  click("Expand Ratings & index");
  expect(rowBy("Rating bucket breakdown", /^BB\b/)).toHaveTextContent("BB2Alpha Corp, Beta Labs");
  for (const [tab, name] of [
    ["Transitions", "Rating transition points"],
    ["Rating medians", "Rating medians"],
  ] as const) {
    fireEvent.click(screen.getByRole("tab", { name: tab }));
    expect(screen.queryByText(/\bcomputed\b/i)).toBeNull();
    expect(tbl(name)).toBeVisible();
  }
  const tip = marketTooltip("62", 7, "1L", "3 to 5 years", "B");
  expect(tip).toBe("+62bps vs median of 7 (1L · 3–5y · B)");
});

it("labels summary table position against the cohort median", async () => {
  mountWorkbench(rows, { query: { cohortStats, monitor } });
  await screen.findByRole("table", { name: "Monitor Summary Table" });
  const key = screen.getByRole("list", { name: /position vs cohort median/i });
  expect(key).toHaveTextContent("△ Above");
  expect(key).toHaveTextContent("○ At");
  expect(key).toHaveTextContent("▽ Below");
});

it("opens the server-supplied rating median with the exact source operands", async () => {
  // U13-R01 synthetic server records. The display must keep both the median and supplied zero.
  const leverage = { value: "3", count: 3, traceId: "b-fy25-median" };
  const zero = { value: "0", count: 3 };
  const gap = { value: null, count: 0 };
  const ratingBuckets = [
    {
      bucket: "B",
      total: 3,
      medians: { netLev: leverage, grossLev: gap, interestCover: gap, dm: gap, ytm: zero },
    },
  ];
  const operands = ["2.00", "3.00", "10.00"].map((value) => ({
    metric: "Net leverage",
    period: "FY2025",
    currency: "USD",
    value,
    unit: "x",
  }));
  const { fetcher } = mountWorkbench(rows, {
    query: { monitor: { ...monitor, ratingBuckets } },
    reply: (path) => {
      if (path === "/connected/coverage/trace/b-fy25-median") {
        return envelope({ formula: "Rating median", totalOperands: 3, operands });
      }
      throw new Error(`Unexpected fixture request: ${path}`);
    },
  });
  await screen.findByRole("region", { name: "Ratings & index" });
  fireEvent.click(screen.getByRole("tab", { name: "Rating medians" }));
  const bucket = within(rowBy("Rating medians", /^B\b/));
  expect(bucket.getByText("3.00x")).toBeVisible();
  expect(bucket.getByText("0.0%")).toBeVisible();
  fireEvent.click(bucket.getByRole("button", { name: "Trace for B Net leverage" }));
  const trace = within(await screen.findByRole("dialog", { name: "Trace" }));
  for (const value of ["2.00x", "3.00x", "10.00x"]) {
    expect(await trace.findByText(`FY2025 · ${value} · USD`)).toBeVisible();
  }
  expect(fetcher.mock.lastCall?.[0]).toBe(
    "/connected/coverage/trace/b-fy25-median?snapshotRevision=fixture&offset=0&limit=50",
  );
});

it("H-1/M-2/L-1..4: handles stacked/solo expand, parity, grain, and guards", () => {
  const spy = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(400);
  const restore = measuredAt(400);
  const onTog = vi.fn();
  const rowP = { ...scP, onToggleExpand: onTog };
  const sc = (e: boolean) => <MonitorScorecardCard {...rowP} expanded={e} />;
  const pair = (e: boolean) => (
    <WorkbenchBentoRow>
      {sc(e)}
      <div />
    </WorkbenchBentoRow>
  );
  const { rerender, unmount } = render(pair(false));
  expect(screen.getByRole("region", { name: "Fundamental credit" })).toHaveClass("col-span-12");
  click("Expand Fundamental credit");
  rerender(pair(true));
  expect(screen.getAllByRole("listitem")).toHaveLength(17);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(onTog).toHaveBeenCalledTimes(2);
  unmount();
  restore();
  spy.mockRestore();
  render(<WorkbenchBentoRow>{sc(false)}</WorkbenchBentoRow>);
  click("Expand Fundamental credit");
  expect(onTog).toHaveBeenCalledTimes(3);
  cleanup();
  const ratios = {
    "FY:2024-Q4": { net_debt_to_ebitda: lev("3.2") },
    "FY:2025-Q4": { net_debt_to_ebitda: lev("3.2") },
  };
  const flat = { key: "f", ratios, "cp1.ratio.net_lev": lev("99") };
  expect(readRatio(flat, "FY:2024-Q4", ["net_debt_to_ebitda"], "x")).toBeNull();
  expect(readRatio(flat, "FY:2025-Q4", ["net_debt_to_ebitda"], "x")?.v).toBe("3.2");
  const dotted = { key: "d", cp1: { ratio: { "cp1.ratio.net_lev": lev("99") } } };
  expect(readRatio(dotted, null, ["net_debt_to_ebitda"], "x")).toBeNull();
  expect(rowCcy({ key: "c", rv: { Currency: "EUR", currency: "USD" } })).toBe("EUR");
  const badRows = [
    { ...rows[0], key: "secret-key", name: "", ratingBucket: "CustomBad" },
    { ...rows[1], key: "beta", runState: "Unverified" },
  ];
  const groups = [{ ...g0, factors: [{ label: "Scale", value: "", count: 4 }] }];
  render(<MonitorScorecardCard {...base} rows={badRows} groups={groups} expanded />);
  for (const q of [/secret-key/, "0.00"]) expect(screen.queryByText(q)).toBeNull();
  cleanup();
  const rt = (rows: QueryRow[]) => (
    <MonitorRatingTabbedCard {...base} rows={rows} periodKey="FY:2025-Q4" expanded />
  );
  const rView = render(rt(badRows));
  expect(rowBy("Rating bucket breakdown", /^BB\b/)).toHaveTextContent("BB1–");
  expect(screen.queryByText(/secret-key/)).toBeNull();
  rView.rerender(rt([]));
  expect(screen.queryByRole("table", { name: "Rating bucket breakdown" })).toBeNull();
});

it.each([
  [3, "4.00", "Technology33.10x4.00x5.00x"],
  [3, "4.001", "Technology3–4.00x–"],
  [5, "5.5", "Technology5–5.50x–"],
] as const)("H-2: sector count %i and exact median %s", (count, value, expected) => {
  const records: Partial<QueryRow>[] = [
    { "cp1.ratio.net_lev": lev("3.10") },
    { cp1: { ratio: { net_lev: lev("4.00") } } },
    { cp1: { ratio: { net_leverage: lev("5.00") } } },
  ];
  const latest = count === 5 ? rows : rows.slice(0, 3).map((r, i) => ({ ...r, ...records[i] }));
  const sectors = [{ ...g0, medians: { net_lev: { value, count, traceId: "t-s" } } }];
  const props = { ...base, rows: latest, periodKey: null, monitor: { ...monitor, sectors } };
  const { rerender } = render(<MonitorSectorChartCard {...props} expanded />);
  const name = "Trace for Technology Median Net Leverage (×) dispersion median";
  expect(screen.getByRole("button", { name })).toBeVisible();
  expect(rowBy("Sector dispersion", /Technology/)).toHaveTextContent(expected);
  const fallback = { ...base, rows: [...latest, { key: "empty", runSector: "Energy" }] };
  rerender(<MonitorSectorChartCard {...fallback} periodKey={null} expanded />);
  expect(rowBy("Sector dispersion", /Energy/)).toHaveTextContent("Energy0–––");
});
