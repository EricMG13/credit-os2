import type { ComponentProps } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToggleChips } from "@/components/kit/ToggleChips";
import { deskBands, ReportBands } from "@/utils/creditColour";
import { pill, pillButton } from "./ScreenerControls";
import { ScreenerLens } from "./ScreenerPreview";
import type { QueryRow } from "./workbenchTypes";

afterEach(cleanup);

const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const levBase = { metric: "net_debt_to_ebitda", period_label: "FY2025", unit: "x", note: null };
const lev = (value: string) => ({
  ...levBase,
  value,
  origin: "computed" as const,
  cohort_key: CK,
  gap_reason: null,
});
const rows: QueryRow[] = [
  {
    key: "alpha",
    name: "Alpha Corp",
    runSector: "Technology",
    composite: "BB-",
    ratingRank: 13,
    status: "proposed",
    finalRecommendation: "Strong OW",
    creditScore: 2,
    cp1: {
      ratio: { net_debt_to_ebitda: lev("6.0") },
      series: { net_debt_to_ebitda: [{ value: "5.0" }, { value: "6.0" }] },
    },
  },
  {
    key: "beta",
    name: "Beta Labs",
    runSector: "Energy",
    composite: "B+",
    ratingRank: 14,
    cp1: { ratio: { net_debt_to_ebitda: lev("7.5") } },
  },
];
const band = { min: "3.2", q1: "3.2", median: "5.0", q3: "7.5", max: "7.5" };
const cohortStats = { count: 3, ...band, cohort_key: CK, excluded: [] };
const scene = (leverage: [number, number] = [5.5, 7]) => (
  <ReportBands value={deskBands({ leverage })}>
    <ScreenerLens
      rows={rows}
      totalCount={2}
      cohortStats={cohortStats}
      mode="issuers"
      columns={null}
      sort={[{ field: "issuer.name", dir: "asc" }]}
      onModeChange={vi.fn()}
      onViewStateChange={vi.fn()}
      onIssuer={vi.fn()}
    />
  </ReportBands>
);

describe("Screener design-grill answer key (AK-DG16 to AK-DG17)", () => {
  it("AK-DG16: renders Row 1 O-25 tabs above Row 2 Segmented and quiet right controls", () => {
    render(scene());
    const tabs = screen.getByRole("tablist", { name: "Column packs" });
    const mode = screen.getByRole("group", { name: "Screener mode" });
    expect(tabs.compareDocumentPosition(mode) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tabs).toHaveClass("border-b", "border-border-hairline");
    expect(within(tabs).getAllByRole("tab")).toHaveLength(5);
    const active = within(tabs).getByRole("tab", { name: "Credit Overview" });
    expect(active).toHaveAttribute("aria-selected", "true");
    expect(active.querySelector("[data-motion]")).toHaveClass("border-fg-brand-primary_alt");
    expect(screen.getByText("2 issuers")).toBeVisible();
    const issuers = within(mode).getByRole("button", { name: "Issuers" });
    expect(issuers).toHaveAttribute("aria-pressed", "true");
    expect(issuers.querySelector("[data-motion]")).toHaveClass("bg-surface-card");

    const cols = screen.getByRole("button", { name: "Columns 9" });
    expect(cols).toHaveClass("min-h-8", "shrink-0", "border-border-hairline");
    expect(cols.className).not.toMatch(/\bshadow-/);
    expect(cols.textContent).not.toMatch(/[()]/);
    expect(within(cols).getByText("9")).toHaveClass("bg-surface-subtle");
    expect(cols.querySelectorAll("svg")).toHaveLength(2);
    fireEvent.click(cols);
    fireEvent.click(screen.getByRole("checkbox", { name: "Currency" }));
    expect(screen.getByRole("button", { name: "Columns 10" })).toBeVisible();
    for (const t of within(tabs).getAllByRole("tab"))
      expect(t).toHaveAttribute("aria-selected", "false");
    const fullFin = within(tabs).getByRole("tab", { name: "Full Financials" });
    fireEvent.click(fullFin);
    expect(fullFin).toHaveAttribute("aria-selected", "true");

    const disp = screen.getByRole("button", { name: "Display" });
    expect(disp).toHaveClass("min-h-8", "shrink-0", "border-border-hairline");
    expect(disp.querySelectorAll("svg")).toHaveLength(2);
    fireEvent.click(disp);
    const panel = document.getElementById(disp.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Display panel");
    expect(panel).toHaveClass("shadow-2", "bg-surface-raised");
    const spark = within(panel).getByRole("switch", { name: "Sparklines" });
    expect(spark).toHaveAttribute("aria-checked", "false");
    fireEvent.keyDown(spark, { key: "Escape" });
    expect(disp).toHaveAttribute("aria-expanded", "false");
    expect(disp).toHaveFocus();

    const exp = screen.getByRole("button", { name: "Export CSV" });
    expect(exp).toHaveClass("shrink-0", "border-border-hairline");
    expect(exp.className).not.toContain("disabled:opacity-50");
    expect(exp.textContent).toBe("Export");
    expect(exp.querySelectorAll("svg")).toHaveLength(1);
  });

  it("AK-DG17: removes dots and computed text, gates pastel bands, and styles active pills", () => {
    const { container, rerender } = render(scene([5.5, 7]));
    const ws = screen.getByRole("region", { name: "Screener workspace" });
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const alphaRow = table.getByRole("row", { name: /Alpha Corp/ });
    expect(alphaRow.querySelector("[data-temperature]")).toBeNull();
    expect(within(ws).queryByText(/\bcomputed\b/i)).toBeNull();
    expect(table.getByRole("button", { name: "Composite rating" }).title).not.toMatch(/computed/i);
    expect(table.getByRole("button", { name: "Net leverage" }).title).not.toMatch(/computed|dot/i);
    expect(container.querySelectorAll('[class*="bg-pastel-"]')).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    fireEvent.click(screen.getByRole("switch", { name: "Pastel Shading" }));
    fireEvent.click(screen.getByRole("switch", { name: "Sparklines" }));
    expect(table.getByText("6.00x").closest('[role="cell"]')).toHaveClass("bg-pastel-amber-fill");
    expect(table.getByText("7.50x").closest('[role="cell"]')).toHaveClass("bg-pastel-red-fill");
    const owCell = table.getByText("Strong OW").closest('[role="cell"]');
    expect(owCell).toHaveClass("bg-pastel-green-fill");
    expect(table.getByRole("img", { name: "Net leverage trend" })).toBeVisible();
    rerender(scene([3, 4]));
    expect(table.getByText("6.00x").closest('[role="cell"]')).toHaveClass("bg-pastel-red-fill");

    cleanup();
    const opts = [
      { value: "FY", label: "FY" },
      { value: "LTM", label: "LTM" },
    ];
    render(
      <>
        {pillButton("Active pill", { "aria-pressed": true })}
        <ToggleChips label="Period" value="FY" onChange={vi.fn()} options={opts} />
      </>,
    );
    expect(pill(true)).toContain("border-success-edge");
    const activePill = screen.getByRole("button", { name: "Active pill" });
    const activeChip = screen.getByRole("radio", { name: "FY" });
    for (const el of [activePill, activeChip]) {
      expect(el).toHaveClass(
        "border-success-edge",
        "bg-surface-selected",
        "text-pastel-blue-ink",
        "focus-visible:outline-2",
      );
      expect(el.className).not.toMatch(/border-border-(?:strong|control)/);
    }
    const periodGroup = screen.getByRole("radiogroup", { name: "Period" });
    expect(periodGroup).toHaveClass("border-border-hairline");
  });
});

const lens = (
  rows: QueryRow[],
  initialPack?: ComponentProps<typeof ScreenerLens>["initialPack"],
) => (
  <ScreenerLens
    rows={rows}
    totalCount={rows.length}
    mode="issuers"
    columns={null}
    initialPack={initialPack}
    sort={[{ field: "issuer.name", dir: "asc" }]}
    onModeChange={vi.fn()}
    onViewStateChange={vi.fn()}
    onIssuer={vi.fn()}
  />
);
const scored: QueryRow[] = [
  {
    key: "cap",
    name: "Capped Co",
    composite: "B+",
    ratingRank: 14,
    ratings: [{ agency: "Moody's", symbol: "B1", watch: null, date: "2025-02-28" }],
    creditScore: 3,
    status: "proposed",
    finalRecommendation: "MW",
    capped: true,
    capReason: "Liquidity cap",
  },
  { key: "none", name: "Blank Co", status: "blank", finalRecommendation: null, creditScore: null },
];

describe("U14 Screener vocabulary and chooser", () => {
  it("U14-S03 names the recommendation column and keeps Proposed and capped beside the cell", () => {
    render(lens(scored, "credit_scorecard"));
    expect(screen.getByRole("columnheader", { name: /^Recommendation/ })).toBeVisible();
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const capped = within(table.getByRole("row", { name: /Capped Co/ }));
    expect(capped.getByText("Proposed")).toBeVisible();
    expect(capped.getByText("capped")).toBeVisible();
    const blank = within(table.getByRole("row", { name: /Blank Co/ }));
    expect(blank.queryByText("Proposed")).toBeNull();
    expect(blank.queryByText("capped")).toBeNull();
  });

  it("U14-S03 shows credit score 3 against its 1 to 5 scale", () => {
    render(lens(scored, "credit_scorecard"));
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const header = table.getByRole("columnheader", { name: /credit score/i });
    const row = table.getByRole("row", { name: /Capped Co/ });
    const scaleInHeader = /1\s*[–-]\s*5/u.test(header.textContent ?? "");
    const scaleInCell = /\b3\s*(?:\/|of|out of)\s*5\b/u.test(row.textContent ?? "");
    expect(scaleInHeader || scaleInCell).toBe(true);
  });

  it("U14-S03 guard: composite, agency grade and agency date stay visible together", () => {
    render(lens(scored, "credit_scorecard"));
    const row = within(screen.getByRole("table", { name: "Screener table" })).getByRole("row", {
      name: /Capped Co/,
    });
    for (const text of ["B+", "B1", "28 Feb 2025"])
      expect(within(row).getByText(text)).toBeVisible();
  });

  it("U14-S04 shows a visible Custom state after a column change and groups the chooser", () => {
    render(lens(scored));
    const columns = screen.getByRole("button", { name: "Columns 9" });
    fireEvent.click(columns);
    const panel = document.getElementById(columns.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Columns panel");
    const groups = within(panel).getAllByRole("group");
    const names = groups.map(
      (group) => group.getAttribute("aria-label") ?? group.textContent ?? "",
    );
    for (const expected of ["Issuer", "Financials", "Market & RV", "Scorecard", "Risk & Posture"])
      expect(names.some((name) => name.startsWith(expected))).toBe(true);
    const currency = within(panel).getByRole("checkbox", { name: "Currency" });
    const owner = groups.find((group) => group.contains(currency));
    expect(
      (owner?.getAttribute("aria-label") ?? owner?.textContent ?? "").startsWith("Issuer"),
    ).toBe(true);
    fireEvent.click(currency);
    // "Customize columns" is the chooser's own heading; the state word is Custom on its own.
    const state = screen
      .queryAllByText(/\bcustom\b/i)
      .filter((el) => !panel.contains(el) && !/customize/i.test(el.textContent ?? ""));
    expect(state.length).toBeGreaterThan(0);
  });

  it("U14-S04 guard: Sparklines and Pastel Shading are off by default", () => {
    render(lens(scored));
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    for (const name of ["Sparklines", "Pastel Shading"])
      expect(screen.getByRole("switch", { name })).toHaveAttribute("aria-checked", "false");
  });
});
