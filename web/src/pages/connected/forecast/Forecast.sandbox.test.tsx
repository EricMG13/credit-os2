import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FORECAST_INPUTS, type PublishedRun } from "../publishedReport";
import { Forecast } from "../report/Forecast";
import { entry } from "../report/fixtures/chartEntry";
import type { ReportView } from "../reportView";

const run = { folder: "current", issuer: "Northbridge" } as PublishedRun;
const BASELINE = "Published Baseline (Locked)";
const SANDBOX = "Analyst Sandbox (Editable)";
const REVENUE = "Revenue growth (pp)";
const CAPEX = "Capex (% of sales, pp)";
const TAX = "Tax & working capital (pp)";
const CASH_PROXY = "Cash proxy (not issuer free cash flow)";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function forecastView(scale?: number | string | null): ReportView {
  const handoff = entry("CP-2G", "Forward credit model");
  const assumptions = {
    currency: "USD",
    scale,
    base: { revenue: { amount: scale === 1000 ? "100000" : "100" } },
  };
  const text = "```json\n" + JSON.stringify(assumptions) + "\n```";
  handoff.sections.push({
    heading: FORECAST_INPUTS,
    level: 2,
    line: 36,
    blocks: [{ type: "text", line: 38, end: 40, text }],
  });
  // A 10% published growth rate takes opening revenue from 100 to 110 to 121.
  // EBITDA = 20% of sales, interest = 5, combined tax/WC and capex = 10% each.
  const rows = [
    ["Revenue", "110", "121"],
    ["EBITDA (as named in Financial foundation)", "22", "24.2"],
    ["Interest", "5", "5"],
    ["Cash taxes", "7", "7.5"],
    ["Working capital", "4", "4.6"],
    ["Cash taxes and working capital, combined", "11", "12.1"],
    ["Model cash from operations", "6", "7.1"],
    ["Capital expenditure (outflow)", "11", "12.1"],
    [CASH_PROXY, "-5", "-5"],
  ].map(([label, ...figures]) => ({
    label,
    band: "Forecast",
    kind: "money",
    total: label === CASH_PROXY,
    cells: figures.map((exact) => ({ status: "value", exact, display: exact })),
  }));
  const cashflow = {
    units: "USD millions",
    limits: [],
    columns: ["FY2027E", "FY2028E"].map((label) => ({ label, group: "Base case" })),
    rows,
  };
  return {
    folder: run.folder,
    catalogue: undefined,
    lead: undefined,
    entries: [handoff],
    modules: [],
    models: [
      {
        id: "model",
        issuerKey: "northbridge",
        runId: run.folder,
        runFolder: run.folder,
        href: "",
        download: "",
        sources: [{ role: "forecast", output: handoff.output.id, sha256: handoff.output.sha256 }],
        cashflow,
      },
    ],
  };
}

function choose(name: string) {
  fireEvent.click(screen.getByRole("button", { name }));
}

function change(name: string, value: string) {
  fireEvent.change(screen.getByRole("spinbutton", { name }), { target: { value } });
}

function comparisonFigures(name: string, index = 0) {
  const table = within(screen.getByRole("table", { name: "Base case forecast comparison" }));
  const label = table.getAllByRole("rowheader", { name })[index];
  const row = label?.closest("tr");
  if (!row) throw new Error(`Missing comparison row for ${name}`);
  return within(row)
    .getAllByRole("cell")
    .slice(1, 3)
    .map((cell) => cell.textContent);
}

function publishedCashProxy() {
  const table = within(screen.getByRole("table", { name: "Forecast grid" }));
  const row = table.getByRole("rowheader", { name: CASH_PROXY }).closest("tr");
  if (!row) throw new Error("Missing published cash proxy");
  return row.textContent;
}

it("keeps the published baseline and preserves sandbox edits until a reset is confirmed", () => {
  render(<Forecast run={run} view={forecastView(1000)} />);
  const originalCashProxy = publishedCashProxy();
  expect(originalCashProxy).toContain("$5m");
  expect(screen.getByRole("button", { name: BASELINE })).toHaveAttribute("aria-pressed", "true");
  expect(screen.queryByRole("spinbutton")).toBeNull();

  choose(SANDBOX);
  expect(screen.getAllByRole("spinbutton")).toHaveLength(4);
  expect(comparisonFigures("Revenue")).toEqual(["110", "110"]);
  change(REVENUE, "10");
  expect(screen.getByText("Unsaved sandbox edits")).toBeVisible();
  expect(screen.getByRole("button", { name: "Open Snapshot" })).toBeDisabled();
  // +10 pp growth gives 100 × 1.20 = 120 in Y1 and 120 × 1.20 = 144 in Y2.
  expect(comparisonFigures("Revenue")).toEqual(["110", "120.0"]);
  expect(comparisonFigures("Revenue", 1)).toEqual(["121", "144.0"]);

  choose(BASELINE);
  expect(screen.queryByRole("spinbutton")).toBeNull();
  expect(screen.queryByRole("table", { name: "Base case forecast comparison" })).toBeNull();
  expect(publishedCashProxy()).toBe(originalCashProxy);
  choose(SANDBOX);
  expect(screen.getByRole("spinbutton", { name: REVENUE })).toHaveValue(10);
  expect(comparisonFigures("Revenue", 1)).toEqual(["121", "144.0"]);

  choose("Reset to Baseline");
  choose("Cancel");
  expect(comparisonFigures("Revenue")).toEqual(["110", "120.0"]);
  choose("Reset to Baseline");
  choose("Confirm reset");
  expect(screen.getByRole("spinbutton", { name: REVENUE })).toHaveValue(0);
  expect(screen.queryByText("Unsaved sandbox edits")).toBeNull();
  expect(comparisonFigures("Revenue")).toEqual(["110", "110"]);
  expect(screen.getByRole("button", { name: SANDBOX })).toHaveFocus();
});

it("moves cash proxy with margin, capex and combined tax/WC overrides", () => {
  render(<Forecast run={run} view={forecastView(1)} />);
  choose(SANDBOX);
  change("EBITDA margin (pp)", "10");
  change(CAPEX, "5");
  change(TAX, "5");
  // At revenue 110, the 11 increase in EBITDA offsets two 5.5 increases in outflows.
  expect(comparisonFigures("EBITDA")).toEqual(["22", "33.0"]);
  expect(comparisonFigures("Capex")).toEqual(["11", "16.5"]);
  expect(comparisonFigures("Cash taxes and working capital")).toEqual(["11", "16.5"]);
  expect(comparisonFigures("Cash proxy")).toEqual(["-5", "-5"]);

  change(TAX, "0");
  expect(comparisonFigures("Cash proxy")).toEqual(["-5", "0.5"]);
});

it.each([undefined, null, 0, 2, "1000"])("disables revenue growth with scale %s", (scale) => {
  render(<Forecast run={run} view={forecastView(scale)} />);
  choose(SANDBOX);
  expect(screen.getByRole("spinbutton", { name: REVENUE })).toBeDisabled();
  expect(screen.getByRole("spinbutton", { name: CAPEX })).toBeEnabled();
  expect(comparisonFigures("Revenue")).toEqual(["110", "110"]);
});

it("opens Credit Snapshot for a verified publication from the matching run", () => {
  const open = vi.spyOn(window, "open").mockReturnValue(null);
  render(<Forecast run={{ ...run, publicationVerified: true }} view={forecastView(1)} />);
  choose(SANDBOX);
  change(CAPEX, "5");

  const snapshot = screen.getByRole("button", { name: "Open Snapshot" });
  expect(snapshot).toBeEnabled();
  expect(snapshot).not.toHaveAccessibleDescription(/save|transfer/i);
  fireEvent.click(snapshot);
  const url = "/connected/deliverables/current/credit-snapshot.html";
  expect(open).toHaveBeenCalledExactlyOnceWith(url, "_blank", "noopener,noreferrer");
});

it("starts locked on a different run and omits controls in previews or without a model", () => {
  const view = forecastView(1);
  const { rerender } = render(<Forecast run={run} view={view} />);
  choose(SANDBOX);
  change(CAPEX, "5");

  rerender(<Forecast run={{ ...run, folder: "other" }} view={view} />);
  expect(screen.getByRole("button", { name: BASELINE })).toHaveAttribute("aria-pressed", "true");
  choose(SANDBOX);
  expect(screen.getByRole("spinbutton", { name: CAPEX })).toHaveValue(0);

  rerender(<Forecast run={run} view={view} preview />);
  expect(screen.queryByRole("group", { name: "Forecast mode" })).toBeNull();
  expect(screen.queryByRole("spinbutton")).toBeNull();
  rerender(<Forecast run={run} view={{ ...view, models: [] }} />);
  expect(screen.queryByRole("group", { name: "Forecast mode" })).toBeNull();
});
