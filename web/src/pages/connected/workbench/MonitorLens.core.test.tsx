import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { MonitorKpiRow } from "./MonitorKpiRow";
import { MonitorLens } from "./MonitorLens";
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

function mount(mode = "editable", portfolioSummary = fund) {
  const meta = { ...metaBase, runStates: mode === "preview" ? ["Test preview"] : empty };
  const query = {
    rows,
    totalCount: 2,
    portfolioSummary,
    excludedCounts: { missing: 0, unverified: 0, preview: 0 },
    monitor: { rated: 1, medianRank: null, outlooks: {}, hasDownside: false, hasCovenants: false },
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
  expect(await screen.findByText("Rated: 1 of 2")).toBeVisible();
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
  expect(await screen.findByText("SYN01SXS88NT")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Start run →" })).toBeNull();
});

it.each<[QueryPayload["signalState"], string]>([
  ["ok", "3 stories in 7 days"],
  ["empty", "No Signal stories in scope"],
  ["stale", "Stale cached projection"],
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
