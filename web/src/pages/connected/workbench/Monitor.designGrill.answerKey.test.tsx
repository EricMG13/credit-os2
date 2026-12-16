import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { marketTooltip } from "../coverage/coverageMath";
import { click, mountWorkbench } from "./invariantFixture";
import { MonitorScorecardCard } from "./MonitorScorecardCard";
import type { MonitorSector, QueryPayload, QueryRow } from "./workbenchTypes";

const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const CORE_S = "Scale|Market position|Leverage|Free cash flow|Liquidity|Interest cover";
const F = [...CORE_S.split("|"), "Technology"];
const rBase = { metric: "net_debt_to_ebitda", period_label: "FY2025", unit: "x" };
const rMeta = { origin: "computed" as const, cohort_key: CK, note: null, gap_reason: null };
const levRatio = (value: string) => ({ ...rBase, ...rMeta, value });
const rowBase = { runState: "Delivered", runSector: "Technology" };
const rawRows = [
  ["alpha", "Alpha Corp", "6.0", 12, "BB", 2, 1, "Strong OW", [1, 2, 3, 4, 1, 4, 1]],
  ["beta", "Beta Labs", "5.0", 13, "BB-", 2, 1, "Modest OW", [1, 2, 3, 5, 2, 5, 2]],
  ["gamma", "Gamma Tech", "4.0", 14, "B+", 4, 3, "MW", [1, 3, 4, 4, 3, 5, 3]],
  ["delta", "Delta Cloud", "7.0", 15, "B", 4, 3, "MW", [1, 3, 4, 5, null, 4, 2]],
] as const;
const rows: QueryRow[] = rawRows.map(([key, name, val, rk, comp, cs, vs, rec, sc]) => ({
  ...rowBase,
  key,
  name,
  ratingRank: rk,
  composite: comp,
  creditScore: cs,
  valuationScore: vs,
  finalRecommendation: rec,
  cp1: { ratio: { net_debt_to_ebitda: levRatio(val) } },
  factors: Object.fromEntries(F.map((l, i) => [l, sc[i] ?? null])),
}));
const S1 = "Scale:1:4|Market position:2.5:4|Leverage:3.5:4|Free cash flow:4.5:4";
const cells = `${S1}|Liquidity:2:3|Interest cover:4.5:4|Technology:2:4`.split("|").map((s) => {
  const [label, v, c] = s.split(":") as [string, string, string];
  return { label, value: Number(v).toFixed(2), count: Number(c), traceId: `tr-${label}` };
});
const medians = { net_lev: { value: "5.5", count: 4, traceId: "tr-lev" } };
const g0 = { sector: "Technology", total: 4, medians, factors: cells };
const groups: MonitorSector[] = [g0];
const band = { min: "4.0", q1: "4.0", median: "5.0", q3: "6.0", max: "7.0" };
const cohortStats = { count: 4, ...band, cohort_key: CK, excluded: [] };
const pt = (date: string, medianRank: number) => ({ date, medianRank });
const pts = [pt("2026-09-30", 12), pt("2026-10-31", 13), pt("2026-11-30", 13)];
const trBase = { historyRetained: true, snapshotCount: 3, window: "3M", hasComparison: true };
const trCounts = { upgrades: 1, downgrades: 1, unchanged: 2, matched: 4, total: 4 };
const trRanks = { priorMedianRank: 12, latestMedianRank: 13, trendPoints: pts };
const ratingTransitions = { ...trBase, ...trCounts, ...trRanks };
const monA = { rated: 4, cappedCount: 0, medianRank: 13, rvLoaded: true, hasCovenants: false };
const monB = { hasDownside: false, medianDm: "380", medianChange: "-0.1", ratingTransitions };
const monC = { outlooks: { Stable: 4 }, runStates: { Delivered: 4 } };
const recs = { "Strong OW": 1, "Modest OW": 1, MW: 2 };
const monitor = { ...monA, ...monB, ...monC, recommendations: recs };
const query: Partial<QueryPayload> = { cohortStats, monitor };
const rowBy = (el: HTMLElement, name: RegExp) => within(el).getByRole("row", { name });

describe("Monitor design-grill answer key (AK-DG18 to AK-DG19)", () => {
  it("AK-DG18: draws 1–5 dot strip, header count, partial counts, and 17 expanded", () => {
    const p = { rows, groups, onTrace: vi.fn(), rvLoaded: true, onToggleExpand: vi.fn() };
    const { rerender } = render(<MonitorScorecardCard {...p} expanded={false} />);
    const card = within(screen.getByRole("region", { name: "Fundamental credit" }));
    expect(card.getByText("Sector means (n ≥ 3) · 1 Strong → 5 Weak")).toBeVisible();
    expect(card.queryByText(/computed/i)).toBeNull();
    for (const t of ["n = 4", "3 / 4"]) expect(card.getByText(t)).toBeVisible();
    expect(card.queryByText("4 / 4")).toBeNull();
    const exp = card.getByRole("button", { name: "Expand Fundamental credit" });
    expect(exp).toHaveClass("min-h-8");
    expect(exp.className).not.toContain("border-border-control");
    expect(exp.className).not.toMatch(/\bshadow-/);
    expect(card.getAllByRole("listitem")).toHaveLength(6);

    for (const [f, val, left, tone] of [
      ["Scale", "1.00", "0%", "green"],
      ["Market position", "2.50", "37.5%", "grey"],
      ["Leverage", "3.50", "62.5%", "amber"],
      ["Free cash flow", "4.50", "87.5%", "red"],
    ] as const) {
      const li = card.getByText(f).closest("li");
      if (!li) throw new Error(`Missing row ${f}`);
      expect(within(li).getByText(val)).toHaveClass(`text-pastel-${tone}-ink`);
      const dot = li.querySelector<HTMLElement>("[data-score-dot]");
      expect(dot).toHaveClass(`bg-pastel-${tone}-ink`);
      expect(dot?.style.left).toBe(left);
      const trBtn = within(li).getByRole("button", { name: `Trace for Technology ${f}` });
      expect(trBtn).toHaveClass("min-h-8", "min-w-8");
    }

    rerender(<MonitorScorecardCard {...p} expanded />);
    const col = card.getByRole("button", { name: "Collapse Fundamental credit" });
    expect(col).toHaveAttribute("aria-expanded", "true");
    expect(card.getAllByRole("listitem")).toHaveLength(17);
    const liq = within(card.getByRole("list")).getByText("Liquidity").closest("li");
    if (!liq) throw new Error("Missing Liquidity row");
    expect(within(liq).getByText("1–3")).toBeVisible();
    const tbl = within(card.getByRole("table", { name: "Technology per-issuer factor scores" }));
    expect(tbl.getByRole("rowheader", { name: "Alpha Corp" })).toBeVisible();
    expect(tbl.getByRole("rowheader", { name: "Delta Cloud" })).toBeVisible();
  });

  it("AK-DG19: removes computed/TemperatureDots and expands Monitor card detail", async () => {
    mountWorkbench(rows, { query });
    const summary = await screen.findByRole("table", { name: "Monitor Summary Table" });
    expect(summary.querySelector("[data-temperature]")).toBeNull();
    expect(within(summary).getByText("Cohort median · n = 4")).toBeVisible();
    for (const [l, n] of Object.entries({ At: 1, Above: 2, Below: 1 }))
      expect(within(summary).getAllByLabelText(`${l} cohort median`)).toHaveLength(n);

    fireEvent.click(screen.getByRole("button", { name: /Recommendation reference/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Standing · CLO" }));
    const btn = await screen.findByRole("button", { name: "Expand Credit Score × Valuation" });
    fireEvent.click(btn);
    expect(screen.queryByText(/\bcomputed\b/i)).toBeNull();
    const heat = within(screen.getByRole("table", { name: "Populated cell breakdown" }));
    expect(heat.getByText(/Alpha Corp.*Beta Labs/)).toBeVisible();
    expect(heat.getByText(/Strong OW.*Modest OW/)).toBeVisible();

    click("Expand Sector fundamentals");
    const sector = screen.getByRole("table", { name: "Sector dispersion" });
    expect(rowBy(sector, /Technology/)).toHaveTextContent("Technology44.00x5.50x7.00x");

    click("Expand Ratings & index");
    const buckets = screen.getByRole("table", { name: "Rating bucket breakdown" });
    expect(rowBy(buckets, /^BB\b/)).toHaveTextContent("BB2Alpha Corp, Beta Labs");
    fireEvent.click(screen.getByRole("tab", { name: "Transitions" }));
    expect(screen.queryByText(/\bcomputed\b/i)).toBeNull();
    expect(screen.getByRole("table", { name: "Rating transition points" })).toBeVisible();

    fireEvent.click(screen.getByRole("tab", { name: "Rating Averages" }));
    expect(screen.queryByText(/\bcomputed\b/i)).toBeNull();
    const tip = marketTooltip("62", 7, "1L", "3 to 5 years", "B");
    expect(tip).toBe("+62bps vs median of 7 (1L · 3–5y · B)");
  });
});
