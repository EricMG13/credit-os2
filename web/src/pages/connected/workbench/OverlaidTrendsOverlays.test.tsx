import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ChartsCompareLens } from "./ChartsCompareLens";
import type { SeriesPayload, SeriesRequest } from "./workbenchTypes";

const metric = "net_debt_to_ebitda";
const actualPeriods = ["FY:2024-Q4", "FY:2025-Q4"];
const row = (entity: string, values: (string | null)[], metricKey = metric) => ({
  entity,
  metric: metricKey,
  rawValues: values,
  transformedValues: values,
  displayValues: values,
  units: values.map(() => "x"),
  origins: values.map(() => null),
  note: null,
  excludedFromTransform: false,
});
const actual = { periods: actualPeriods, series: [row("A", ["2", "3"])] };
const warning = "Ambiguous RV instrument history rows were withheld.";
type SeriesData = Omit<SeriesPayload, "anchorPeriod">;
function bodyOf(init?: RequestInit) {
  if (typeof init?.body !== "string") throw new Error("Expected a JSON request body");
  return JSON.parse(init.body) as SeriesRequest;
}

function openTrends(
  respond: (request: SeriesRequest) => { data: SeriesData; warnings?: string[] },
) {
  const fetch = vi.fn((address: string, init?: RequestInit) => {
    expect(address).toBe("/connected/coverage/series");
    expect(init?.method).toBe("POST");
    const request = bodyOf(init);
    const { data, warnings = [] } = respond(request);
    return Promise.resolve(
      Response.json({
        schemaVersion: 2,
        snapshotRevision: "R1",
        data: { anchorPeriod: null, ...data },
        warnings,
      }),
    );
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <ChartsCompareLens
      context={{ scope: { kind: "all" }, recommendationReference: { kind: "none" } }}
      rows={[{ key: "A" }, { key: "B" }]}
      selectedKeys={new Set(["A", "B"])}
      snapshotRevision="R1"
      cohortRevision="R1"
      getRevision={() => "R1"}
      reloadRevision={() => false}
      periodKey={null}
      onIssuer={vi.fn()}
      onTrace={vi.fn()}
    />,
  );
  return () => bodyOf(fetch.mock.lastCall?.[1]);
}

const button = (name: string) => screen.getByRole("button", { name });
const commands = (path: Element) => path.getAttribute("d")?.match(/[ML]/g);
const coordinates = (path: Element) =>
  [...(path.getAttribute("d") ?? "").matchAll(/[ML] (\S+) (\S+)/g)].map(([, x, y]) => [
    Number(x),
    Number(y),
  ]);

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([true, false])("splits forecast paths with shared start = %s", async (shared) => {
  const periods = [
    ...actualPeriods,
    "FY:2026-Q4",
    "FY:2026-Q4E",
    "FY:2027-Q4",
    "FY:2027-Q4E",
    "FY:2029-Q4E",
  ];
  const series = [
    row("A", ["2", "3", null, "4", null, "5"]),
    shared
      ? row("B", ["5", "4", null, "3", null, "2"])
      : row("B", ["5", "4", "3", null, "2", null, "1"]),
  ];
  const request = openTrends((request) => ({
    data: request.includeForecast ? { periods, series } : actual,
  }));
  await screen.findByTestId("paired-delta-card");
  expect(request().includeForecast).toBeUndefined();
  const toggle = button("Show forecast");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(toggle).toHaveClass("bg-surface-selected", "min-h-8", "min-w-8");
  const [forecastA, forecastB] = await screen.findAllByTestId("forecast-path");
  const [actualA, actualB] = screen.getAllByTestId("series-path");
  expect(request().includeForecast).toBe(true);
  for (const [actual, projected] of [
    [actualA, forecastA],
    [actualB, forecastB],
  ] as const) {
    if (!actual || !projected) throw new Error("Missing issuer path");
    expect(actual).toHaveAttribute("stroke-dasharray", "none");
    expect(projected).toHaveAttribute("stroke-dasharray", "6 4");
    if (projected === forecastB && !shared) {
      expect(commands(projected)).toEqual(["M"]);
      expect(coordinates(projected)[0]).not.toEqual(coordinates(actual).at(-1));
    } else {
      expect(commands(projected)?.slice(0, 2)).toEqual(["M", "L"]);
      expect(coordinates(projected)[0]).toEqual(coordinates(actual).at(-1));
    }
  }
  expect(
    within(screen.getByRole("list", { name: "Legend" })).getByText("Dashed = Forecast"),
  ).toBeVisible();
  expect(screen.queryAllByTestId("forecast-divider")).toHaveLength(shared ? 1 : 0);
  if (shared) {
    const divider = screen.getByTestId("forecast-divider");
    expect(within(divider).getByText("Forecast")).toBeVisible();
    expect(divider.querySelector("path")).toHaveAttribute("stroke-dasharray", "4 3");
  }
});

it.each([
  { year: 2025, gap: false, commands: ["M", "L", "M"] },
  { year: 2025, gap: true, commands: ["M", "L", "M"] },
  { year: 2024, gap: false, commands: ["M", "L", "M", "L"] },
])("joins FY2023 to FY$year forecast only when adjacent (explicit gap: $gap)", async (fixture) => {
  const periods = [
    "FY:2022-Q4",
    "FY:2023-Q4",
    ...(fixture.gap ? ["FY:2024-Q4"] : []),
    `FY:${String(fixture.year)}-Q4E`,
  ];
  const series = [row("A", fixture.gap ? ["1", "2", null, "3"] : ["1", "2", "3"])];
  openTrends(({ includeForecast }) => ({ data: includeForecast ? { periods, series } : actual }));
  fireEvent.click(button("Show forecast"));
  const forecast = await screen.findByTestId("forecast-path");
  const reported = screen.getByTestId("series-path");
  expect([...(commands(reported) ?? []), ...(commands(forecast) ?? [])]).toEqual(fixture.commands);
  if (fixture.year === 2024) expect(coordinates(forecast)[0]).toEqual(coordinates(reported).at(-1));
});

it("names the missing metric while drawing the available forecast", async () => {
  const periods = [...actualPeriods, "FY:2026-Q4E"];
  const series = [row("A", ["2", "3", "4"], "ebitda"), row("A", ["2", "3", null], "ebitda_margin")];
  const request = openTrends(({ includeForecast }) => ({
    data: includeForecast ? { periods, series } : actual,
  }));
  fireEvent.click(screen.getByRole("button", { name: /^Metrics:/ }));
  const metricsGroup = screen.getByRole("group", { name: "Metrics" });
  fireEvent.click(within(metricsGroup).getByRole("checkbox", { name: "EBITDA margin" }));
  fireEvent.click(within(metricsGroup).getByRole("checkbox", { name: "EBITDA" }));
  fireEvent.click(within(metricsGroup).getByRole("checkbox", { name: "Net leverage" }));
  fireEvent.click(button("Show forecast"));
  expect(
    await screen.findByText("No forecast points for EBITDA margin in this selection."),
  ).toBeVisible();
  expect(request().metrics).toEqual(["ebitda_margin", "ebitda"]);
  const chart = screen.getByRole("img", { name: "EBITDA · x chart" });
  expect(within(chart).getByTestId("forecast-path")).toBeVisible();
  expect(screen.getAllByTestId("forecast-path")).toHaveLength(1);
});

it("plots UTC elapsed days, breaks missing days, and shows exact RV values and warnings", async () => {
  const dates = ["2026-12-02", "2026-11-01", "2026-11-02"];
  const request = openTrends(({ rvOverlay }) => {
    if (!rvOverlay) return { data: actual };
    const bid = rvOverlay === "Bid";
    const values = bid ? ["98.25", "96.75", "97.50"] : ["325", "300", "310"];
    const rvHistory = [
      {
        entity: "A",
        id: "history-1",
        label: "Alpha / BBG000BLNNH6 · Tranche 1 · " + rvOverlay,
        unit: bid ? "pts" : "bps",
        instrumentId: "loan-1",
        points: dates.map((date, i) => ({
          date,
          value: values[i] ?? "",
          dateSource: i === 2 ? ("read_time" as const) : ("workbook_cell" as const),
        })),
      },
    ];
    return { data: { ...actual, rvHistory }, warnings: bid ? [warning] : [] };
  });
  const select = screen.getByLabelText("RV overlay");
  fireEvent.change(select, { target: { value: "Mid 3Y DM" } });
  expect(
    await screen.findByText("Alpha · Tranche 1 · Mid 3Y DM", { selector: "li" }),
  ).toBeVisible();
  expect(request().rvOverlay).toBe("Mid 3Y DM");
  const chart = screen.getByRole("region", { name: "Stored RV history" });
  expect(within(chart).getByText("Cohort snapshot · elapsed-day daily RV history")).toBeVisible();
  expect(within(chart).getByText("Date inferred from read time")).toBeVisible();
  expect(chart).not.toHaveTextContent("BBG000BLNNH6");
  expect(chart.querySelector('[aria-label*="BBG000BLNNH6"]')).toBeNull();
  const path = screen.getByTestId("rv-history-path");
  expect(commands(path)).toEqual(["M", "L", "M"]);
  const [[x1 = NaN] = [], [x2 = NaN] = [], [x3 = NaN] = []] = coordinates(path);
  expect(x3).toBeGreaterThan(x1);
  expect((x2 - x1) / (x3 - x1)).toBeCloseTo(1 / 31, 8);
  fireEvent.change(select, { target: { value: "Bid" } });
  expect(await screen.findByRole("alert")).toHaveTextContent(warning);
  expect(request().rvOverlay).toBe("Bid");
  fireEvent.click(button("Data Table"));
  const table = screen.getByRole("region", { name: "RV history table" });
  expect(table).toHaveAttribute("tabindex", "0");
  expect(table).toHaveClass("tabular-nums");
  expect(table).not.toHaveTextContent("BBG000BLNNH6");
  expect(within(table).getByRole("table")).toHaveAccessibleName(
    /Stored RV history\s*Cohort snapshot · elapsed-day daily RV history/,
  );
  expect(
    within(table).getByRole("row", {
      name: "Alpha · Tranche 1 · Bid 2026-11-02 Date inferred from read time 97.50 pts",
    }),
  ).toBeVisible();
  expect(
    within(table).getByRole("row", { name: "Alpha · Tranche 1 · Bid 2026-12-02 98.25 pts" }),
  ).toBeVisible();
  expect(screen.queryByTestId("rv-history-path")).toBeNull();
  fireEvent.change(select, { target: { value: "None" } });
  expect(await screen.findByRole("table", { name: "Financial series" })).toBeVisible();
  expect(request().rvOverlay).toBeUndefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("sends each producer-supported RV measure with exact spelling", async () => {
  const request = openTrends(() => ({ data: actual }));
  const select = screen.getByLabelText("RV overlay");
  const measures = ["Mid 3Y DM", "Bid", "Mid YTM", "OAS", "Z-Spread", "Index Statistics"];
  expect(
    within(select)
      .getAllByRole<HTMLOptionElement>("option")
      .map(({ value }) => value),
  ).toEqual(["None", ...measures]);
  for (const measure of measures) {
    fireEvent.change(select, { target: { value: measure } });
    expect(await screen.findByText("No stored RV history for this selection.")).toBeVisible();
    expect(request().rvOverlay).toBe(measure);
  }
});

it("matches distinct tranche 7 and 8 path styles to their legend swatches", async () => {
  const rvHistory = Array.from({ length: 8 }, (_, i) => ({
    entity: "A",
    id: String(i),
    instrumentId: String(i),
    label: `Alpha · Tranche ${String(i + 1)} · Bid`,
    unit: "pts",
    points: [
      { date: "2026-11-01", value: String(90 + i), dateSource: "workbook_cell" as const },
      { date: "2026-11-02", value: String(91 + i), dateSource: "workbook_cell" as const },
    ],
  }));
  openTrends(() => ({ data: { ...actual, rvHistory } }));
  fireEvent.change(screen.getByLabelText("RV overlay"), { target: { value: "Bid" } });
  const paths = await screen.findAllByTestId("rv-history-path");
  const legend = within(screen.getByRole("list", { name: "RV history legend" }));
  const dashes = [6, 7].map((i) => {
    const dash = paths[i]?.getAttribute("stroke-dasharray");
    expect(dash).toBeTruthy();
    const entry = legend.getByText(`Alpha · Tranche ${String(i + 1)} · Bid`);
    expect(entry.querySelector("path")).toHaveAttribute("stroke-dasharray", dash);
    return dash;
  });
  expect(new Set(dashes).size).toBe(2);
});

it("gives Index Statistics a separate chart for each native unit", async () => {
  const rvHistory = [
    ["3Y DM", "bps"],
    ["YTM", "%"],
    ["Avg Price", "pts"],
  ].map(([measure, unit]) => ({
    entity: "",
    id: measure ?? "",
    instrumentId: "",
    label: "Index · " + (measure ?? ""),
    unit: unit ?? "",
    points: [
      {
        date: "2026-11-01",
        value: unit === "bps" ? "300" : "5",
        dateSource: "workbook_cell" as const,
      },
    ],
  }));
  openTrends(() => ({ data: { ...actual, rvHistory } }));
  fireEvent.change(screen.getByLabelText("RV overlay"), { target: { value: "Index Statistics" } });
  for (const unit of ["bps", "%", "pts"])
    expect(await screen.findByRole("img", { name: "Stored RV history · " + unit })).toBeVisible();
});
