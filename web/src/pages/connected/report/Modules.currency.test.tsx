// Owner ruling 2026-11-26: a structured money unit is drawn as the currency's symbol on the
// Modules page. Input is the retained TransDigm FY2024 CP-1 handoff (outdated evidence: shape and
// scope only), whose Unit cells and entity key say "USD millions". Module-written prose and row
// labels keep their words (DESIGN.md), so the check reads the structured unit surfaces only.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { cp1Entry } from "./leads/fixtures/load";
import { Modules } from "./Modules";
import { regionNamed } from "./regionQueries";

afterEach(cleanup);

it("draws the CP-1 page's structured money units as $m, not USD millions or US$m", () => {
  const entry = cp1Entry();
  const view = {
    entries: [entry],
    modules: [{ id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = {
    folder: "run",
    issuer: "TransDigm",
    asOf: "2024-09-30",
    modules: {},
  } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-1" />);
  // The basis line joins Currency and Unit.
  const header = screen.getByRole("region", { name: "Financial foundation" }); // G-6
  expect(header.textContent).toContain("Fiscal year end September 30 · $m · US GAAP");
  for (const name of [
    "Earnings and debt",
    "Cash conversion",
    "Capital structure",
    "Debt maturities",
  ]) {
    // G-13
    const figures = regionNamed(name); // G-6
    expect(figures).toHaveTextContent("$m");
    expect(figures).not.toHaveTextContent(/USD millions|US\$m/);
  }
  expect(regionNamed("Findings")).toHaveTextContent(
    // G-6
    "All money columns below are USD millions at the annual end.",
  );
});
