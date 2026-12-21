import type { ComponentProps } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToggleChips } from "@/components/kit/ToggleChips";
import { deskBands, ReportBands } from "@/utils/creditColour";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { pill, pillButton } from "./ScreenerControls";
import { ScreenerLens } from "./ScreenerPreview";
import type { QueryRow } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals().restoreAllMocks();
});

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
    expect(tabs).toHaveClass("before:bg-border-secondary");
    expect(tabs).not.toHaveClass("border-b");
    expect(tabs).not.toHaveClass("border-border-hairline");
    expect(within(tabs).getAllByRole("tab")).toHaveLength(5);
    const active = within(tabs).getByRole("tab", { name: "Credit Overview" });
    expect(active).toHaveAttribute("aria-selected", "true");
    expect(active).toHaveClass("text-sm", "font-semibold", "px-0.5", "pb-2.5", "pt-0");
    expect(active).toHaveClass("text-brand-secondary");
    expect(active).not.toHaveClass("pt-1");
    expect(active).not.toHaveClass("pb-2");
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
    expect(within(panel).queryByRole("switch", { name: "Sparklines" })).toBeNull();
    const pastel = within(panel).getByRole("switch", { name: "Pastel Shading" });
    expect(pastel).toHaveAttribute("aria-checked", "false");
    fireEvent.keyDown(pastel, { key: "Escape" });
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
    expect(screen.queryByRole("switch", { name: "Sparklines" })).toBeNull();
    fireEvent.click(screen.getByRole("switch", { name: "Pastel Shading" }));
    expect(table.getByText("6.00x").closest('[role="cell"]')).toHaveClass("bg-pastel-amber-fill");
    expect(table.getByText("7.50x").closest('[role="cell"]')).toHaveClass("bg-pastel-red-fill");
    const owCell = table.getByText("Strong OW").closest('[role="cell"]');
    expect(owCell).toHaveClass("bg-pastel-green-fill");
    expect(table.queryByRole("img", { name: /trend/i })).toBeNull();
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

  it("AK-CS1: switches column packs without refetching when active sort survives", async () => {
    const e: never[] = [];
    const env = (data: unknown) =>
      Response.json({
        schemaVersion: 2,
        snapshotRevision: "r1",
        generatedAt: "2026-12-21",
        warnings: e,
        data,
      });
    const meta = {
      totalCount: 2,
      rvLoaded: true,
      taxonomy: { l1: e, l2: e, l3: e, subGroup: e, deskGroup: e },
      instrumentCurrencies: e,
      signalState: null,
      runSectors: e,
      runStates: e,
      portfolios: e,
      recReferences: e,
      watchlists: e,
      periods: e,
      ratingBuckets: e,
      pathways: e,
      currencies: e,
    };
    const queryData = {
      rows,
      totalCount: 2,
      portfolioSummary: null,
      signalState: null,
      excludedCounts: { unverified: 0, preview: 0, missing: 0 },
      cohortStats,
      cohortTraceId: null,
      cohortQualifyingCount: 3,
      cohortExcluded: e,
    };
    const queries: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (url.startsWith("/connected/screens") || url === "/connected/watchlists")
        return Promise.resolve(new Response(null, { status: 404 }));
      if (url.endsWith("/meta")) return Promise.resolve(env(meta));
      if (url.endsWith("/connected/coverage/query")) {
        queries.push(typeof init?.body === "string" ? init.body : "");
        return Promise.resolve(env(queryData));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    render(<CoverageWorkbench initialSearch={new URLSearchParams("lens=screener")} />);
    await screen.findByRole("row", { name: /Alpha Corp/ });
    const initialQueries = queries.length;
    expect(initialQueries).toBeGreaterThan(0);
    expect(queries[0]).toContain('"sort":[{"field":"issuer.name","dir":"asc"}]');
    for (const label of ["Full Financials", "Market & RV"]) {
      fireEvent.click(screen.getByRole("tab", { name: label }));
      expect(screen.queryByText("Updating view…")).toBeNull();
      await act(() => Promise.resolve());
      expect(screen.getByRole("tab", { name: label })).toHaveAttribute("aria-selected", "true");
      expect(screen.queryByText("Updating view…")).toBeNull();
      expect(queries).toHaveLength(initialQueries);
    }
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
    const scaleInHeader = /1\s*[–-]\s*5/u.test(header.textContent);
    const scaleInCell = /\b3\s*(?:\/|of|out of)\s*5\b/u.test(row.textContent);
    expect(scaleInHeader || scaleInCell).toBe(true);
  });

  it("U14-S03 / AK-CS2: draws composite and latest date with agency tooltip", async () => {
    const ratingRows: QueryRow[] = [
      {
        key: "dual",
        name: "Dual Co",
        composite: "BB-",
        ratingRank: 13,
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: "2025-02-28" },
          { agency: "S&P", symbol: "BB-", watch: "Neg", date: "2025-06-15" },
        ],
      },
      {
        key: "undated",
        name: "Undated Co",
        composite: "B+",
        ratingRank: 14,
        runAsOf: "2025-12-31",
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: null },
          { agency: "Fitch", symbol: "B+", watch: null, date: "Not stated" },
        ],
      },
      { key: "nr-empty", name: "Unrated Empty", composite: "NR", ratingRank: null },
      {
        key: "nr-agency",
        name: "Unrated Agency",
        composite: "NR",
        ratingRank: null,
        ratings: [{ agency: "Moody's", symbol: "Caa1", watch: null, date: "2025-04-10" }],
      },
    ];
    const focusByKeyboard = (el: HTMLElement) => {
      fireEvent.keyDown(document.body, { key: "Tab" });
      act(() => {
        el.focus();
      });
    };
    render(lens(ratingRows, "credit_scorecard"));
    const tableEl = screen.getByRole("table", { name: "Screener table" });
    const table = within(tableEl);
    const ratingIndex = table
      .getAllByRole("columnheader")
      .findIndex((el) => /Composite rating/.test(el.textContent));
    if (ratingIndex < 0) throw new Error("Missing Composite rating column");
    const ratingCell = (name: RegExp) => {
      const cell = table.getByRole("row", { name }).children.item(ratingIndex);
      if (!(cell instanceof HTMLElement)) throw new Error("Missing rating cell");
      return cell;
    };

    const dualCell = ratingCell(/Dual Co/);
    expect(dualCell).toHaveTextContent("BB-");
    expect(dualCell).toHaveTextContent("15 Jun 2025");
    expect(dualCell).not.toHaveTextContent(/Moody's|S&P|B1|Neg/);
    const dualTrigger = within(dualCell).getByRole("button", { name: /BB-.*15 Jun 2025/ });
    focusByKeyboard(dualTrigger);
    const dualTip = await screen.findByRole("tooltip");
    expect(tableEl).not.toContainElement(dualTip);
    expect(dualTip.querySelector(".shadow-2")).not.toBeNull();
    expect(dualTip.querySelectorAll("span.block").length).toBeGreaterThanOrEqual(2);
    expect(dualTip).toHaveTextContent("Composite BB-");
    expect(dualTip).toHaveTextContent(/Moody's.*B1.*28 Feb 2025/s);
    expect(dualTip).toHaveTextContent(/S&P.*BB-.*watch\s*:?\s*Neg.*15 Jun 2025/is);
    fireEvent.keyDown(dualTrigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });

    const undatedCell = ratingCell(/Undated Co/);
    expect(within(undatedCell).getByText("B+")).toBeVisible();
    expect(within(undatedCell).getByText(/date not stated/i)).toHaveClass("sr-only");
    expect(undatedCell).not.toHaveTextContent(/31 Dec 2025|2025-12-31|Moody's|Fitch|B1/);

    const nrEmptyCell = ratingCell(/Unrated Empty/);
    expect(nrEmptyCell).toHaveTextContent("–");
    expect(within(nrEmptyCell).queryByRole("button")).toBeNull();

    const nrAgencyCell = ratingCell(/Unrated Agency/);
    expect(nrAgencyCell).not.toHaveTextContent(/Moody's|Caa1|10 Apr 2025/);
    const nrTrigger = within(nrAgencyCell).getByRole("button", { name: "–" });
    focusByKeyboard(nrTrigger);
    const nrTip = await screen.findByRole("tooltip");
    expect(tableEl).not.toContainElement(nrTip);
    expect(nrTip.querySelector(".shadow-2")).not.toBeNull();
    expect(nrTip).toHaveTextContent("Agency ratings");
    expect(nrTip).toHaveTextContent(/Moody's.*Caa1.*10 Apr 2025/s);
    fireEvent.keyDown(nrTrigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });
  });

  it("AK-CS2: compares partial, full, invalid, and timestamped agency dates", () => {
    const dateRows: QueryRow[] = [
      {
        key: "full-vs-year",
        name: "Alpha Date",
        composite: "BB",
        ratingRank: 12,
        ratings: [
          { agency: "Moody's", symbol: "Ba2", watch: null, date: "2025" },
          { agency: "S&P", symbol: "BB", watch: null, date: "2025-06-15" },
        ],
      },
      {
        key: "year-vs-prior",
        name: "Beta Date",
        composite: "B+",
        ratingRank: 14,
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: "2025-12-31" },
          { agency: "S&P", symbol: "B+", watch: null, date: "2026" },
        ],
      },
      {
        key: "timestamp-vs-invalid",
        name: "Gamma Date",
        composite: "B",
        ratingRank: 15,
        ratings: [
          { agency: "Moody's", symbol: "B2", watch: null, date: "2025-13-45" },
          { agency: "S&P", symbol: "B", watch: null, date: "2025-06-05T12:00:00Z" },
        ],
      },
    ];
    render(lens(dateRows, "credit_scorecard"));
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const alpha = table.getByRole("row", { name: /Alpha Date/ });
    expect(alpha).toHaveTextContent("15 Jun 2025");
    const beta = table.getByRole("row", { name: /Beta Date/ });
    expect(beta).toHaveTextContent("2026");
    expect(beta).not.toHaveTextContent("31 Dec 2025");
    const gamma = table.getByRole("row", { name: /Gamma Date/ });
    expect(gamma).toHaveTextContent("5 Jun 2025");
    expect(gamma).not.toHaveTextContent("2025-13-45");
  });

  it("U14-S04 shows a visible Custom state after a column change and groups the chooser", () => {
    render(lens(scored));
    const columns = screen.getByRole("button", { name: "Columns 9" });
    fireEvent.click(columns);
    const panel = document.getElementById(columns.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Columns panel");
    const groups = within(panel).getAllByRole("group");
    const names = groups.map((group) => group.getAttribute("aria-label") ?? group.textContent);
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
      .filter((el) => !panel.contains(el) && !/customize/i.test(el.textContent));
    expect(state.length).toBeGreaterThan(0);
  });

  it("U14-S04 guard: Sparklines is removed and Pastel Shading is off by default", () => {
    render(lens(scored));
    fireEvent.click(screen.getByRole("button", { name: "Display" }));
    expect(screen.queryByRole("switch", { name: "Sparklines" })).toBeNull();
    expect(screen.getByRole("switch", { name: "Pastel Shading" })).toHaveAttribute(
      "aria-checked",
      "false",
    );
  });
});
