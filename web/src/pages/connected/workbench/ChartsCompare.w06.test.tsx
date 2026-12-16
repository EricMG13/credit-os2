import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChartsCompareLens } from "./ChartsCompareLens";
import type { QueryRow, SeriesPayload, SeriesRequest } from "./workbenchTypes";

const metric = "net_debt_to_ebitda";
const ltm = "LTM:2026-Q3";
const fy24 = "FY:2024-Q4";
const fy25 = "FY:2025-Q4";

function ratioCell(value: string, period: string) {
  return {
    metric,
    period_label: period,
    value,
    unit: "x",
    origin: "stated" as const,
    cohort_key: [...period.split(":"), "consolidated", "multiple", "USD"],
    note: null,
    gap_reason: null,
  };
}

const alRow = (name = "Allison Transmission"): QueryRow => ({
  key: "alsn",
  name,
  ratios: {
    [fy24]: { [metric]: ratioCell("1.460", fy24) },
    [fy25]: { [metric]: ratioCell("1.370", fy25) },
    [ltm]: { [metric]: ratioCell("2.900", ltm) },
  },
});

const props = {
  context: { scope: { kind: "all" as const }, recommendationReference: { kind: "none" as const } },
  snapshotRevision: "R1",
  cohortRevision: "R1",
  getRevision: () => "R1",
  reloadRevision: () => false,
  periodKey: null,
  onIssuer: vi.fn(),
  onTrace: vi.fn(),
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("includes LTM/Q3-26 by default, formats 2-dp ratios via displayNumber while keeping trace exact, and uses quiet cohort captions", async () => {
  const requests: SeriesRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string, init?: RequestInit) => {
      if (address.startsWith("/connected/coverage/trace/")) {
        return Promise.resolve(
          Response.json({
            schemaVersion: 2,
            snapshotRevision: "R1",
            warnings: [],
            data: {
              formula: "Published financial series",
              totalOperands: 3,
              operands: [
                {
                  issuerName: "Allison Transmission",
                  metric,
                  period: fy24,
                  value: "1.460",
                  unit: "x",
                },
                {
                  issuerName: "Allison Transmission",
                  metric,
                  period: ltm,
                  value: "2.900",
                  unit: "x",
                },
              ],
            },
          }),
        );
      }
      expect(address).toBe("/connected/coverage/series");
      const raw = typeof init?.body === "string" ? init.body : "{}";
      const body = JSON.parse(raw) as SeriesRequest;
      requests.push(body);
      const payload: SeriesPayload = {
        periods: [fy24, fy25, ltm, "9M:2026-Q3"],
        anchorPeriod: null,
        series: [
          {
            entity: "alsn",
            metric,
            rawValues: ["1.460", "1.370", "2.900", null],
            transformedValues: ["1.460", "1.370", "2.900", null],
            displayValues: ["1.460", "1.370", "2.900", null],
            units: ["x", "x", "x", null],
            origins: ["stated", "stated", "stated", null],
            note: null,
            excludedFromTransform: false,
            traceId: "tr-alsn",
          },
        ],
      };
      return Promise.resolve(
        Response.json({ schemaVersion: 2, snapshotRevision: "R1", data: payload, warnings: [] }),
      );
    }),
  );

  render(<ChartsCompareLens {...props} rows={[alRow()]} selectedKeys={new Set(["alsn"])} />);

  const chartRegion = await screen.findByRole("region", { name: "Overlaid trends chart" });
  expect(requests[0]?.periodKind).toBe("");
  const svg = within(chartRegion).getByRole("img", { name: /Net leverage/ });
  // Must format 1.370 -> 1.37x and 2.900 -> 2.90x (no 3-dp 1.370 / 1.460 / 2.900 on axis)
  expect(svg.textContent).not.toMatch(/1\.460|1\.370|2\.900/);
  expect(svg.textContent).toContain("1.37x");
  expect(svg.textContent).toContain("2.90x");
  // Chronological X axis puts LTM Q3-26 after 2025-Q4 and drops redundant all-null 9M:2026-Q3
  expect(within(svg).getByText("LTM Q3-26")).toBeVisible();
  expect(within(svg).queryAllByText("2026-Q3")).toHaveLength(0);

  // Quiet in-card cohort caption with n < 3 gate preserved
  const cohortNote = screen.getByText(/LTM Q3-26 · Cohort band hidden \(n = 1 < 3\)/);
  expect(cohortNote.parentElement).toHaveClass("text-caption");
  expect(screen.queryByTestId("cohort-iqr-band")).toBeNull();

  // Data Table formats via displayNumber (1.46x, 1.37x, 2.90x) while Trace keeps exact 1.460
  fireEvent.click(screen.getByRole("button", { name: "Data Table" }));
  const row = within(screen.getByRole("row", { name: /^Allison Transmission / }));
  expect(row.getByText("1.46x · stated")).toBeVisible();
  expect(row.getByText("1.37x · stated")).toBeVisible();
  expect(row.getByText("2.90x · stated")).toBeVisible();
  expect(screen.queryByText(/1\.460/)).toBeNull();

  fireEvent.click(row.getByRole("button", { name: /^Trace/ }));
  const dialog = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(dialog).findByText(/1\.460/)).toBeVisible();
});

it("renders a 2-point overlay line chart with an in-card summary strip instead of a paired card", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json({
          schemaVersion: 2,
          snapshotRevision: "R1",
          warnings: [],
          data: {
            periods: [fy24, fy25],
            anchorPeriod: null,
            series: [
              {
                entity: "alsn",
                metric,
                rawValues: ["1.460", "1.370"],
                transformedValues: ["1.460", "1.370"],
                displayValues: ["1.460", "1.370"],
                units: ["x", "x"],
                origins: ["stated", "stated"],
                note: null,
                excludedFromTransform: false,
                traceId: "tr-2pt",
              },
            ],
          },
        }),
      ),
    ),
  );

  render(
    <ChartsCompareLens
      {...props}
      rows={[
        {
          key: "alsn",
          name: "Allison Transmission",
          ratios: {
            [fy24]: { [metric]: ratioCell("1.460", fy24) },
            [fy25]: { [metric]: ratioCell("1.370", fy25) },
          },
        },
      ]}
      selectedKeys={new Set(["alsn"])}
    />,
  );

  expect(await screen.findByTestId("series-path")).toBeVisible();
  expect(screen.queryByTestId("paired-delta-card")).toBeNull();
  const strip = within(screen.getByRole("list", { name: "Series summary" }));
  expect(strip.getByText("FY24")).toBeVisible();
  expect(strip.getByText("1.46x")).toBeVisible();
  expect(strip.getByText("FY25")).toBeVisible();
  expect(strip.getByText("1.37x")).toBeVisible();
  expect(strip.getByText("–0.09x")).toBeVisible();
});

it("replaces native <select multiple> with keyboard-accessible token-styled checkbox popovers", async () => {
  const requests: SeriesRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_address: string, init?: RequestInit) => {
      const raw = typeof init?.body === "string" ? init.body : "{}";
      requests.push(JSON.parse(raw) as SeriesRequest);
      return Promise.resolve(
        Response.json({
          schemaVersion: 2,
          snapshotRevision: "R1",
          warnings: [],
          data: { periods: [], anchorPeriod: null, series: [] },
        }),
      );
    }),
  );

  render(
    <ChartsCompareLens
      {...props}
      rows={[alRow(), { key: "dana", name: "Dana Incorporated" }]}
      selectedKeys={new Set(["alsn"])}
    />,
  );

  await screen.findByRole("region", { name: "Overlaid trends chart" });
  expect(document.querySelectorAll("select[multiple]")).toHaveLength(0);

  const metricsBtn = screen.getByRole("button", { name: /Metrics/ });
  expect(metricsBtn).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(metricsBtn);
  expect(metricsBtn).toHaveAttribute("aria-expanded", "true");

  const popover = screen.getByRole("group", { name: "Metrics" });
  const gross = within(popover).getByRole("checkbox", { name: "Gross margin" });
  fireEvent.click(gross);
  expect(requests.at(-1)?.metrics).toEqual(["net_debt_to_ebitda", "gross_margin"]);

  act(() => {
    gross.focus();
  });
  fireEvent.keyDown(popover, { key: "Escape" });
  expect(metricsBtn).toHaveAttribute("aria-expanded", "false");
  expect(metricsBtn).toHaveFocus();

  // Low #3: ArrowDown on trigger opens & focuses first checkbox, Tab-out / blur closes popover
  fireEvent.keyDown(metricsBtn, { key: "ArrowDown" });
  expect(metricsBtn).toHaveAttribute("aria-expanded", "true");
  const reopened = screen.getByRole("group", { name: "Metrics" });
  const firstBox = within(reopened).getAllByRole("checkbox")[0];
  expect(firstBox).toBeDefined();
  expect(firstBox).toHaveFocus();
  if (firstBox) {
    fireEvent.blur(firstBox, { relatedTarget: screen.getByLabelText("Period kind") });
  }
  expect(metricsBtn).toHaveAttribute("aria-expanded", "false");
});

it("keeps missing-endpoint issuers in summary strip, uses inline minus & bps deltas, and drops unselected n<3 non-FY peers", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json({
          schemaVersion: 2,
          snapshotRevision: "R1",
          warnings: [],
          data: {
            periods: [fy24, fy25],
            anchorPeriod: null,
            series: [
              {
                entity: "alsn",
                metric: "ebitda_margin",
                rawValues: ["20.0", "22.5"],
                transformedValues: ["20.0", "22.5"],
                displayValues: ["20.0", "22.5"],
                units: ["%", "%"],
                origins: ["stated", "stated"],
                note: null,
                excludedFromTransform: false,
              },
              {
                entity: "dana",
                metric: "ebitda_margin",
                rawValues: ["-1.5", null],
                transformedValues: ["-1.5", null],
                displayValues: ["-1.5", null],
                units: ["%", null],
                origins: ["stated", null],
                note: null,
                excludedFromTransform: false,
              },
            ],
          },
        }),
      ),
    ),
  );

  render(
    <ChartsCompareLens
      {...props}
      rows={[
        alRow(),
        { key: "dana", name: "Dana Incorporated" },
        {
          key: "unselected_peer",
          name: "Peer X",
          ratios: {
            "9M:2026-Q1": {
              ebitda_margin: {
                ...ratioCell("18.5", "9M:2026-Q1"),
                metric: "ebitda_margin",
                unit: "%",
                cohort_key: ["9M", "2026-Q1", "consolidated", "percent", "USD"],
              },
            },
          },
        },
      ]}
      selectedKeys={new Set(["alsn", "dana"])}
    />,
  );

  fireEvent.change(screen.getByLabelText("Chart template"), {
    target: { value: "Gross & EBITDA Margin Progression" },
  });

  const strip = within(await screen.findByRole("list", { name: /series summary/i }));
  expect(screen.queryByTestId("paired-delta-card")).toBeNull();
  expect(strip.getByText("Dana Incorporated")).toBeVisible();
  expect(strip.getByText("–1.5%")).toBeVisible();
  expect(strip.getByText("+250bps")).toBeVisible();
  expect(screen.queryByText(/9M Q1-26/)).toBeNull();
});

it("surfaces latest LTM/Q3-26 ratio in Side-by-Side Compare when periodKey is null and cp1.ratio lacks it", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn((address: string) => {
      expect(address).toBe("/connected/coverage/compare");
      return Promise.resolve(
        Response.json({
          schemaVersion: 2,
          snapshotRevision: "R1",
          warnings: [],
          data: {
            benchmarkId: "b",
            columns: [
              {
                key: "alsn",
                name: "Allison Transmission",
                isBenchmark: false,
                deltaPeriod: ltm,
                deltaVsBenchmark: { "cp1.ratio.net_debt_to_ebitda": "0.400" },
                cp1: { ratio: {} },
                ratios: {
                  [ltm]: { [metric]: ratioCell("2.900", ltm) },
                },
              },
              {
                key: "b",
                name: "Peer B",
                isBenchmark: true,
                deltaPeriod: ltm,
                deltaVsBenchmark: {},
                cp1: { ratio: {} },
                ratios: {
                  [ltm]: { [metric]: ratioCell("2.500", ltm) },
                },
              },
            ],
          },
        }),
      );
    }),
  );

  render(
    <ChartsCompareLens
      {...props}
      rows={[alRow(), { key: "b", name: "Peer B" }]}
      selectedKeys={new Set(["alsn", "b"])}
    />,
  );

  fireEvent.click(screen.getByRole("tab", { name: "Side-by-Side Compare" }));
  const row = await screen.findByRole("row", { name: /^Net leverage / });
  expect(within(row).getByText("2.90x")).toBeVisible();
  expect(within(row).getByText("2.50x")).toBeVisible();
  expect(within(row).getByText(/Δ vs Benchmark 0\.40x/)).toBeVisible();
});

it("returns a dash delta instead of subtracting a unitless endpoint from a unit-bearing endpoint", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(
        Response.json({
          schemaVersion: 2,
          snapshotRevision: "R1",
          warnings: [],
          data: {
            periods: [fy24, fy25],
            anchorPeriod: null,
            series: [
              {
                entity: "alsn",
                metric: "ebitda",
                rawValues: ["100", "240"],
                transformedValues: ["100", "240"],
                displayValues: ["100", "240"],
                units: [null, "USD millions"],
                origins: ["stated", "stated"],
                note: null,
                excludedFromTransform: false,
              },
            ],
          },
        }),
      ),
    ),
  );

  render(
    <ChartsCompareLens
      {...props}
      rows={[
        {
          key: "alsn",
          name: "Allison Transmission",
          ratios: {
            [fy24]: {
              ebitda: {
                ...ratioCell("100", fy24),
                metric: "ebitda",
                unit: "",
              },
            },
            [fy25]: {
              ebitda: {
                ...ratioCell("240", fy25),
                metric: "ebitda",
                unit: "USD millions",
              },
            },
          },
        },
      ]}
      selectedKeys={new Set(["alsn"])}
    />,
  );

  fireEvent.change(screen.getByLabelText("Chart template"), {
    target: { value: "FCF & Cash Conversion" },
  });
  const metricsBtn = screen.getByRole("button", { name: /Metrics/ });
  fireEvent.click(metricsBtn);
  const popover = screen.getByRole("group", { name: "Metrics" });
  const ebitdaBox = within(popover).getByRole("checkbox", { name: "EBITDA" });
  const fcfBox = within(popover).getByRole("checkbox", { name: "Free cash flow" });
  const convBox = within(popover).getByRole("checkbox", { name: "FCF conversion" });
  if ((fcfBox as HTMLInputElement).checked) fireEvent.click(fcfBox);
  if ((convBox as HTMLInputElement).checked) fireEvent.click(convBox);
  if (!(ebitdaBox as HTMLInputElement).checked) fireEvent.click(ebitdaBox);

  const strip = within(await screen.findByRole("list", { name: "Series summary" }));
  expect(strip.getByText("–")).toBeVisible();
  expect(strip.queryByText(/140/)).toBeNull();
});
