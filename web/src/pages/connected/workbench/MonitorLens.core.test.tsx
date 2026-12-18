import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { MonitorKpiRow } from "./MonitorKpiRow";
import { MonitorLens } from "./MonitorLens";
import { MonitorRatingTabbedCard } from "./MonitorRatingTabbedCard";
import { MonitorScorecardCard } from "./MonitorScorecardCard";
import { ScopedSignalStrip } from "./ScopedSignalStrip";
import type { QueryPayload, QueryRow } from "./workbenchTypes";

const empty: never[] = [];
const rows = [
  {
    key: "a",
    name: "Acme",
    cp1: { ratio: { net_debt_to_ebitda: { value: "5.5", unit: "x" } } },
    rv: { mid_3y_dm: 350, Δ1M: "-2.5" },
  },
  { key: "b", name: "Beta" },
];
const limits = ["compliant", "compliant", "watch", "breached", "unknown"].map((s) => ({
  parameter: s,
  state: s,
  limit: "5%",
  currentExposure: "6%",
}));
const fund = {
  heldPositions: 3,
  matchedPositions: 2,
  weightLabel: "% Priced MV",
  complianceCounts: { compliant: 2, watch: 1, breached: 1, unknown: 1 },
  limits,
  uncoveredHoldings: [
    { row: 2, borrower: "New borrower", identifiers: ["SYN01SXS88NT"], weight: "2" },
  ],
};
const stories = {
  a: { name: "Acme", count7d: 3, stories: [{ id: 1, headline: "CP-1 filed", date: "2026-12-05" }] },
};
const metaBase = {
  totalCount: 2,
  taxonomy: { l1: empty, l2: empty, deskGroup: empty },
  runSectors: empty,
  portfolios: empty,
  watchlists: empty,
  periods: empty,
  recReferences: empty,
};

function mount(
  mode = "editable",
  portfolioSummary: typeof fund | null = fund,
  previewOnly = false,
) {
  const queryRows = previewOnly
    ? [
        {
          ...rows[0],
          key: "preview",
          name: "Acme Preview",
          composite: "B+",
          runState: "Test preview",
        },
      ]
    : rows;
  const meta = {
    ...metaBase,
    totalCount: queryRows.length,
    rvLoaded: false,
    runStates: mode === "preview" ? ["Test preview"] : empty,
  };
  const query = {
    rows: queryRows,
    totalCount: queryRows.length,
    portfolioSummary,
    excludedCounts: { missing: 0, unverified: 0, preview: 0 },
    monitor: {
      rated: previewOnly ? 0 : 1,
      medianRank: null,
      medianDm: null,
      medianChange: null,
      cappedCount: 0,
      outlooks: {},
      recommendations: {},
      runStates: {},
      rvLoaded: false,
      hasDownside: false,
      hasCovenants: false,
    },
  };
  const res = (data: unknown) =>
    Promise.resolve(
      Response.json({ schemaVersion: 2, snapshotRevision: "rev", warnings: empty, data }),
    );
  vi.stubGlobal("fetch", (u: string) =>
    u.startsWith("/connected/screens") || u === "/connected/watchlists"
      ? Promise.resolve(new Response("{}", { status: 404 }))
      : res(u.endsWith("/meta") ? meta : u.includes("/issuer/") ? rows[0] : query),
  );
  render(<CoverageWorkbench readOnly={mode === "readOnly"} />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("keeps holdings and rated counts separate, controls selection, and opens inspector", async () => {
  mount();
  expect(await screen.findByText("Eligible rated: 1 of 2 issuers in scope")).toBeVisible();
  expect(screen.getByText("% Priced MV")).toBeVisible();
  const scopeParagraph = screen
    .getByRole("heading", { name: "Scope coverage" })
    .parentElement?.querySelector("p");
  expect(scopeParagraph).toHaveTextContent(/^2 Covered · 1 Uncovered$/);
  expect(scopeParagraph).toBeVisible();
  const mandateParagraph = screen
    .getByRole("heading", { name: "Mandate pulse" })
    .parentElement?.querySelector("p");
  expect(mandateParagraph).toHaveTextContent(
    /^2 compliant · 1 watch · 1 breached · 1 unknown \(of 5\)$/,
  );
  expect(mandateParagraph).toBeVisible();
  expect(screen.getByRole("link", { name: "Start run →" })).toHaveAttribute(
    "href",
    "/start?issuer=New%20borrower",
  );
  const table = within(screen.getByRole("table", { name: "Monitor Summary Table" }));
  expect(screen.queryByRole("button", { name: /^Expand/ })).toBeNull();
  expect(screen.getByRole("button", { name: "Open full screener →" })).toBeVisible();
  for (const t of ["5.50x", "350bps", "(2.5 pts)"]) expect(table.getByText(t)).toBeVisible();
  const summaryTable = screen.getByRole("table", { name: "Monitor Summary Table" });
  expect(summaryTable.querySelector("[data-temperature]")).toBeNull();
  const check = table.getByRole("checkbox", { name: "Select Acme" });
  fireEvent.click(check);
  expect(check).toBeChecked();
  expect(screen.getByText("1 selected")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
  expect(check).not.toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Hide table" }));
  expect(screen.getByRole("button", { name: "Show table" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show table" }));
  fireEvent.click(table.getByRole("button", { name: "Open details for Acme" }));
  expect(await screen.findByRole("dialog", { name: "Issuer inspector" })).toBeVisible();
});

it("reports eligible ratings once and explains why the preview grade is excluded", async () => {
  // U13-M01 synthetic preview-only payload reproducing Northbridge aggregate eligibility.
  mount("preview", null, true);
  const table = within(await screen.findByRole("table", { name: "Monitor Summary Table" }));
  expect(table.getByText("B+")).toBeVisible();
  const ratings = screen.getAllByText(/(?:eligible rated|rated:|[0-9]+ rated)/i);
  expect(ratings).toHaveLength(1);
  expect(ratings[0]).toHaveTextContent("Eligible rated: 0 of 1 issuer in scope");
  expect(screen.getByText(/Test preview ratings are excluded/)).toBeVisible();
  expect(screen.getAllByText(/Select a recommendation reference/i)).toHaveLength(1);
  expect(screen.getAllByText(/^RV book not loaded$/i)).toHaveLength(1);
});

it("gives mandate figures shared headings and preserves the missing headroom", async () => {
  mount();
  const mandate = within(await screen.findByRole("table", { name: "Mandate compliance" }));
  for (const name of ["Limit", "Exposure", "Headroom"]) {
    expect(mandate.getByRole("columnheader", { name })).toBeVisible();
  }
  const breached = within(mandate.getByRole("row", { name: /^breached/i }));
  for (const name of ["5%", "6%", "–", "breached"]) {
    expect(breached.getByRole("cell", { name })).toBeVisible();
  }
  const holdings = within(screen.getByRole("table", { name: "Uncovered holdings" }));
  const borrower = within(holdings.getByRole("row", { name: /New borrower/ }));
  expect(borrower.getByRole("cell", { name: "2.0%" })).toBeVisible();
  expect(borrower.getByRole("link", { name: "Start run →" })).toHaveAttribute(
    "href",
    "/start?issuer=New%20borrower",
  );
});

it.each(["readOnly", "preview"])("hides draft actions for %s", async (mode) => {
  mount(mode);
  expect(await screen.findByText("Mandate compliance")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Start run →" })).toBeNull();
});

it("draws the retained identifier for an uncovered holding with a blank borrower", async () => {
  mount("editable", {
    ...fund,
    uncoveredHoldings: [{ row: 2, borrower: "   ", identifiers: ["SYN01SXS88NT"], weight: "2" }],
  });
  const holding = await screen.findByText("SYN01SXS88NT");
  expect(holding).toBeVisible();
  expect(holding.closest("tr")).toHaveTextContent("2.0%");
  expect(screen.queryByRole("link", { name: "Start run →" })).toBeNull();
});

it.each<[QueryPayload["signalState"], string]>([
  ["ok", "3 stories in 7 days"],
  ["empty", "No Signal stories in scope"],
  ["stale", "Signal stories may be out of date"],
  ["locked", "Signal locked"],
  ["disconnected", "Signal disconnected"],
  ["disabled", "Signal disabled"],
])("draws the %s Signal state", (signalState, text) => {
  render(
    <ScopedSignalStrip
      signalState={signalState}
      signalStories={signalState === "ok" ? stories : {}}
    />,
  );
  const strip = within(screen.getByRole("region", { name: "Scoped Signal" }));
  expect(strip.getByText(text)).toBeVisible();
  expect(strip.getByRole("link", { name: "Open Signal →" })).toHaveAttribute("href", "/signal");
  if (signalState === "ok") {
    expect(strip.queryByText("Financial foundation filed")).toBeNull();
    fireEvent.click(strip.getByRole("button", { name: "Show previews" }));
    expect(strip.getByText("Financial foundation filed")).toBeVisible();
    expect(strip.getByText("2026-12-05")).toBeVisible();
    expect(strip.getByRole("link", { name: "Acme" })).toHaveAttribute("href", "/coverage?issuer=a");
  }
});

it("handles missing Signal date, unavailable pluralization, and 100%-covered portfolio", async () => {
  render(
    <ScopedSignalStrip
      signalState="locked"
      signalStories={{ a: { name: "Acme", count7d: 1, stories: [{ title: "Debt update" }] } }}
    />,
  );
  expect(screen.getByText("– stories in 7 days")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Show previews" }));
  expect(screen.getByText("Debt update")).toBeVisible();
  cleanup();
  mount("editable", { ...fund, limits: empty, uncoveredHoldings: empty });
  expect(await screen.findByText("What's missing · 4")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Mandate compliance" })).toBeNull();
  cleanup();
  mount("editable", { ...fund, uncoveredHoldings: empty });
  expect(await screen.findByText("What's missing · 3")).toBeVisible();
});

it("uses h2 headings across Monitor KPIs, Bento cards, Scope summary, and Mandate compliance without h1->h3 skips", async () => {
  mount();
  expect(await screen.findByRole("heading", { level: 2, name: "Scope coverage" })).toBeVisible();
  expect(screen.getByRole("heading", { level: 1, name: "Coverage" })).toBeVisible();
  for (const name of [
    "Composite rating & outlook",
    "Proposed rec mix",
    "Mandate pulse",
    "2 issuers in scope",
    "Credit Score × Valuation",
    "Mandate compliance",
    "Uncovered holdings",
    "Biggest movers",
  ]) {
    expect(screen.getByRole("heading", { level: 2, name })).toBeVisible();
  }
  const bentoRow = screen.getByRole("region", { name: "Biggest movers" }).parentElement;
  expect(bentoRow).toHaveClass("items-start");
  expect(bentoRow).not.toHaveClass("items-stretch");
});

it("compacts empty rating buckets behind a toggle and omits empty factor progress bars when n < 3", () => {
  const singleRow = {
    key: "alsn",
    name: "Allison Transmission",
    runState: "Delivered",
    composite: "BB-",
    ratingRank: 13,
    runSector: "Industrials",
    factors: { Scale: 2, Liquidity: 3 },
  };
  const payload: QueryPayload = {
    rows: [singleRow],
    totalCount: 1,
    portfolioSummary: null,
    signalState: null,
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    cohortExcluded: [],
    excludedCounts: { missing: 0, preview: 0, unverified: 0 },
    monitor: {
      rated: 1,
      medianRank: 13,
      outlooks: {},
      runStates: { Delivered: 1 },
      recommendations: {},
      cappedCount: 0,
      rvLoaded: false,
      hasCovenants: false,
      hasDownside: false,
      medianDm: null,
      medianChange: null,
    },
  };
  const { container } = render(
    <>
      <MonitorKpiRow data={payload} showRec={false} />
      <MonitorLens
        data={payload}
        showRec={false}
        canStart={false}
        heatmapRows={[singleRow]}
        activeCell={null}
        onSelectCell={vi.fn()}
      >
        {null}
      </MonitorLens>
    </>,
  );
  // Fundamental credit: h2 card title -> h3 sector title, and zero empty progress bar tracks when n < 3.
  const scorecard = within(screen.getByRole("region", { name: "Fundamental credit" }));
  expect(scorecard.getByRole("heading", { level: 2, name: "Fundamental credit" })).toBeVisible();
  expect(scorecard.getByRole("heading", { level: 3, name: "Industrials" })).toBeVisible();
  expect(scorecard.getByText(/Sector mean withheld/i)).toBeVisible();
  expect(
    screen
      .getByRole("region", { name: "Fundamental credit" })
      .querySelectorAll(".h-1\\.5, [data-score-dot]"),
  ).toHaveLength(0);

  // Ratings histogram: hides the 23 empty buckets by default and offers an accessible toggle.
  const ratings = within(screen.getByRole("region", { name: "Ratings & index" }));
  expect(ratings.getByText("BB-")).toBeVisible();
  expect(ratings.queryByText("AAA")).toBeNull();
  expect(ratings.queryByText("NR")).toBeNull();
  const toggle = ratings.getByRole("button", { name: "Show empty rating buckets" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle).toHaveClass("min-h-8");
  fireEvent.click(toggle);
  expect(ratings.getByText("AAA")).toBeVisible();
  expect(ratings.getByText("NR")).toBeVisible();
  const hide = ratings.getByRole("button", { name: "Hide empty rating buckets" });
  expect(hide).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(hide);
  expect(ratings.queryByText("AAA")).toBeNull();
  expect(container.querySelectorAll("h1")).toHaveLength(0);
});

it("draws a one-issuer rating bar at exactly one fortieth of the longest", () => {
  // U13-R03 synthetic histogram, with 40 B+, 1 BB-, and 0 AAA.
  const rows = [
    ...Array.from({ length: 40 }, (_, i) => ({ key: `b${String(i)}`, composite: "B+" })),
    { key: "bb", composite: "BB-" },
  ];
  render(
    <MonitorRatingTabbedCard
      rows={rows}
      rvLoaded={false}
      expanded={false}
      periodKey={null}
      onToggleExpand={vi.fn()}
    />,
  );
  const ratings = within(screen.getByRole("region", { name: "Ratings & index" }));
  const fill = (grade: string) => {
    const row = ratings.getByText(grade).parentElement;
    return row?.querySelector<HTMLElement>("[aria-hidden=true] > span");
  };
  expect(ratings.getByText("B+").parentElement).toHaveTextContent("B+40");
  expect(ratings.getByText("BB-").parentElement).toHaveTextContent("BB-1");
  expect(fill("B+")?.style.width).toBe("100%");
  expect(fill("BB-")?.style.width).toBe("2.5%");
  expect(ratings.queryByText("AAA")).toBeNull();
  fireEvent.click(ratings.getByRole("button", { name: "Show empty rating buckets" }));
  expect(ratings.getByText("AAA").parentElement).toHaveTextContent("AAA0");
  expect(fill("AAA")).toBeNull();
});

it("does not emit n < 3 inequality when total >= 3 but factor means are still null", () => {
  const sparseRows: QueryRow[] = [
    { key: "r1", name: "R1", runState: "Delivered", runSector: "Retail", factors: { Scale: 2 } },
    { key: "r2", name: "R2", runState: "Delivered", runSector: "Retail", factors: { Scale: 3 } },
    {
      key: "r3",
      name: "R3",
      runState: "Delivered",
      runSector: "Retail",
      factors: { Liquidity: 4 },
    },
    { key: "r4", name: "R4", runState: "Delivered", runSector: "Retail", factors: {} },
  ];
  render(
    <MonitorScorecardCard
      rows={sparseRows}
      rvLoaded={false}
      expanded={false}
      onToggleExpand={vi.fn()}
    />,
  );
  const scorecard = within(screen.getByRole("region", { name: "Fundamental credit" }));
  expect(
    scorecard.getByText(
      "Sector mean withheld (fewer than 3 numeric factor scores) · Supplied counts only",
    ),
  ).toBeVisible();
  expect(scorecard.queryByText(/n = 4 < 3/)).toBeNull();
});
