// G-28 on Forward model: the chip restricts the model's own forecast columns to the selected kind.
// Synthetic model (FY2026E and Q1 2026E columns), built from the model contract; not a real handoff.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { markdownHandoff } from "./leads/lead.fixture";
import { Modules } from "./Modules";
import { PublishedTraceProvider } from "./PublishedTrace";

afterEach(cleanup);

const run = { folder: "run", issuer: "Issuer", asOf: "2025-03-31" } as PublishedRun;
const snapshot = { chips: {} } as Snapshot;
const cell = (exact: string) => ({ exact, display: exact, status: "value" });

function handoff(): OutputEntry {
  const entry = markdownHandoff(
    "CP-2G",
    [
      "## Findings",
      "### Bottom line",
      "Revenue grows in the published base case.",
      "### Forecast inputs (machine-readable)",
      "```json",
      JSON.stringify({
        years: [{ year: 2026, start: "2026-01-01", end: "2026-12-31" }],
        currency: "USD",
        base_drivers: { revenue_growth: { values: [0.1], rationale: "Written base" } },
      }),
      "```",
    ].join("\n"),
    { id: "run/a.md", href: "downloads/run/a/CP-2G.md", sha256: "a".repeat(64) },
  );
  return { ...entry, selected: true };
}

function model(entry: OutputEntry) {
  return {
    id: entry.output.id,
    issuerKey: "issuer",
    runId: "run",
    runFolder: "run",
    href: "",
    download: entry.output.href.replace(/CP-2G\.md$/u, "annual.md"),
    sources: [{ output: entry.output.id, sha256: entry.output.sha256, role: "forecast" }],
    cashflow: {
      limits: [],
      units: "USD millions",
      columns: [
        { label: "FY2026E", group: "Base case", start: "2026-01-01", end: "2026-12-31" },
        { label: "Q1 2026E", group: "Base case", start: "2026-01-01", end: "2026-03-31" },
      ],
      rows: [
        {
          label: "Revenue",
          band: "P&L",
          kind: "money",
          total: true,
          cells: ["400", "100"].map(cell),
        },
      ],
    },
  };
}

function open() {
  const entry = handoff();
  const view: ReportView = {
    entries: [entry],
    models: [model(entry)],
    catalogue: undefined,
    lead: undefined,
    modules: [{ id: "CP-2G", name: "Forward credit model", state: "Delivered", outputs: [entry] }],
  };
  return render(
    <PublishedTraceProvider
      snapshot={snapshot}
      folder={run.folder}
      entries={[entry]}
      route="modules"
    >
      <Modules snapshot={snapshot} run={run} view={view} module="CP-2G" />
    </PublishedTraceProvider>,
  );
}

const grid = () => within(screen.getByRole("table", { name: "Forecast grid" }));
const chip = (name: string) => screen.getByRole("radio", { name });

it("offers FY and Quarter, FY selected: the grid draws FY2026E and not Q1 2026E", () => {
  open();
  expect(
    screen.getAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ }).map((c) => c.textContent),
  ).toEqual(["FY", "Quarter"]);
  expect(chip("FY")).toHaveAttribute("aria-checked", "true");
  expect(grid().queryByText(/Q1-26/)).toBeNull();
  expect(grid().getByText(/FY26E/)).toBeVisible();
});

it("pressing Quarter draws Q1 2026E and not FY2026E", () => {
  open();
  fireEvent.click(chip("Quarter"));
  expect(chip("Quarter")).toHaveAttribute("aria-checked", "true");
  expect(grid().getByText(/Q1-26/)).toBeVisible();
  expect(grid().queryByText(/FY26E/)).toBeNull();
});
