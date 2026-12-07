import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { ScopedSignalStrip } from "./ScopedSignalStrip";
import type { QueryPayload } from "./workbenchTypes";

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
  for (const t of [
    "2 Covered",
    "1 Uncovered",
    "% Priced MV",
    "2 compliant · 1 watch · 1 breached · 1 unknown (of 5)",
  ])
    expect(screen.getByText(t)).toBeVisible();
  expect(screen.getByRole("link", { name: "Start run →" })).toHaveAttribute(
    "href",
    "/start?issuer=New%20borrower",
  );
  const table = within(screen.getByRole("table", { name: "Monitor Summary Table" }));
  expect(screen.queryByRole("button", { name: /^Expand/ })).toBeNull();
  expect(screen.getByRole("button", { name: "Open full Screener →" })).toBeVisible();
  for (const t of ["350bps", "(2.5 pts)"]) expect(table.getByText(t)).toBeVisible();
  expect(table.getByLabelText("warm: 5.5x to 7.0x band")).toBeVisible();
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
