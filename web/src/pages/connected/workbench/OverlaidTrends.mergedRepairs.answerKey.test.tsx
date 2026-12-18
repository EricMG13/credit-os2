// Answer key for merged-PR repairs run merged-pr-repairs-2026-12-17, slice 2 (W1, W4, PR-12).
// Expected values are written literally from the spec; nothing here calls a production helper.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OverlaidTrendsView } from "./OverlaidTrendsView";
import type { QueryRow, SeriesPayload, SeriesRequest } from "./workbenchTypes";

const ctx = { scope: { kind: "all" as const }, recommendationReference: { kind: "none" as const } };
const FY23 = "FY:2023-Q4";
const FY24 = "FY:2024-Q4";
const FY25 = "FY:2025-Q4";
const PERIODS = [FY24, FY25];
type Origin = "stated" | "computed" | null;

const line = (
  entity: string,
  metric: string,
  values: (string | null)[],
  units: (string | null)[],
) => ({
  entity,
  metric,
  rawValues: values,
  transformedValues: values,
  displayValues: values,
  units,
  origins: values.map((v): Origin => (v == null ? null : "stated")),
  note: null,
  excludedFromTransform: false,
  traceId: `tr-${entity}-${metric}`,
});

const cell = (period: string, value: string, unit: string, currency: string) => ({
  metric: "revenue",
  period_label: period,
  value,
  unit,
  origin: "stated" as const,
  cohort_key: [...period.split(":"), "group", "money", currency],
  note: null,
  gap_reason: null,
});

// Three USD members observed in FY24 only, three EUR members observed in FY25 only.
const member = (key: string, period: string, value: string, unit: string, currency: string) => ({
  key,
  name: `Issuer ${key.toUpperCase()}`,
  ratios: { [period]: { revenue: cell(period, value, unit, currency) } },
});
const cohortRows: QueryRow[] = [
  member("a", FY24, "100", "USD millions", "USD"),
  member("b", FY24, "200", "USD millions", "USD"),
  member("c", FY24, "300", "USD millions", "USD"),
  member("d", FY25, "400", "EUR millions", "EUR"),
  member("e", FY25, "500", "EUR millions", "EUR"),
  member("f", FY25, "600", "EUR millions", "EUR"),
];

// Only Issuer A has a published series: revenue in USD and EBITDA margin, FY24 only.
const published: Record<string, Record<string, ReturnType<typeof line>>> = {
  a: {
    revenue: line("a", "revenue", ["100", null], ["USD millions", null]),
    ebitda_margin: line("a", "ebitda_margin", ["20.0", null], ["%", null]),
  },
};
const respondRevenue = (req: SeriesRequest): SeriesPayload => ({
  periods: PERIODS,
  anchorPeriod: null,
  series: req.entities.flatMap((entity) =>
    req.metrics.flatMap((metric) => published[entity]?.[metric] ?? []),
  ),
});

const res = (data: unknown) =>
  Promise.resolve(Response.json({ schemaVersion: 2, snapshotRevision: "R1", warnings: [], data }));
function mountView(rows: QueryRow[], sel: string[], respond: (r: SeriesRequest) => SeriesPayload) {
  const reqs: SeriesRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, init?: RequestInit) => {
      const req = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as SeriesRequest;
      reqs.push(req);
      return res(respond(req));
    }),
  );
  const pinned = { snapshotRevision: "R1", cohortRevision: "R1", getRevision: () => "R1" };
  const props = { ...pinned, context: ctx, rows, selectedKeys: new Set(sel) };
  render(<OverlaidTrendsView {...props} reloadRevision={() => false} />);
  return { reqs };
}
const set = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const btn = (name: string | RegExp) => screen.getByRole("button", { name });
const chartRegion = () => screen.findByRole("region", { name: "Overlaid trends chart" });

// Raw Revenue as the only metric: add Revenue first (the picker refuses an empty set), then drop Net leverage.
async function chooseRawRevenueOnly(reqs: SeriesRequest[]) {
  await chartRegion();
  fireEvent.click(btn(/^Metrics:/));
  const pop = within(screen.getByRole("group", { name: "Metrics" }));
  fireEvent.click(pop.getByRole("checkbox", { name: "Revenue" }));
  fireEvent.click(pop.getByRole("checkbox", { name: "Net leverage" }));
  await waitFor(() => {
    expect(reqs.at(-1)?.metrics).toEqual(["revenue"]);
    expect(reqs.at(-1)?.transform).toBe("raw");
  });
}

const cellUnder = (table: HTMLElement, row: HTMLElement, header: string) => {
  const headers = within(table)
    .getAllByRole("columnheader")
    .map((h) => h.textContent);
  const col = headers.indexOf(header);
  expect(col).toBeGreaterThan(0);
  // The row headers (Issuer, Metric) are the leading columns; every other column is a cell.
  const rowHeaders = within(row).getAllByRole("rowheader").length;
  const found = within(row).getAllByRole("cell")[col - rowHeaders];
  expect(found).toBeDefined();
  return found as HTMLElement;
};

const USD_COHORT = "Median $200m · Q1 $100m · Q3 $300m · n = 3";
const EUR_COHORT = "Median €500m · Q1 €400m · Q3 €600m · n = 3";

async function expectCohortsKeepTheirOwnUnitAndPeriod() {
  fireEvent.click(btn("Table"));
  const table = await screen.findByRole("table", { name: "Financial series" });
  const rows = within(table).getAllByRole("row", { name: /^Cohort band/ });
  const cohortCell = (header: string) => {
    const found = rows
      .map((row) => cellUnder(table, row, header))
      .find((c) => /Median/.test(c.textContent));
    expect(found).toBeDefined();
    return found as HTMLElement;
  };
  const usd = cohortCell("FY24");
  const eur = cohortCell("FY25");
  expect(usd).toHaveTextContent(USD_COHORT);
  expect(usd).not.toHaveTextContent("€");
  expect(eur).toHaveTextContent(EUR_COHORT);
  expect(eur).not.toHaveTextContent("$");
  // The trace keeps each member's written value, unit and period.
  fireEvent.click(within(usd).getByRole("button", { name: "Trace FY24" }));
  const usdTrace = within(await screen.findByRole("dialog", { name: "Trace" }));
  for (const [who, value] of [
    ["A", "100"],
    ["B", "200"],
    ["C", "300"],
  ] as const) {
    expect(await usdTrace.findByText(`Issuer ${who} · revenue`)).toBeVisible();
    expect(await usdTrace.findByText(new RegExp(`2024-Q4 · ${value} USD millions`))).toBeVisible();
  }
  expect(usdTrace.queryByText(/EUR/)).toBeNull();
  fireEvent.click(btn("Close"));
  fireEvent.click(within(eur).getByRole("button", { name: "Trace FY25" }));
  const eurTrace = within(await screen.findByRole("dialog", { name: "Trace" }));
  for (const [who, value] of [
    ["D", "400"],
    ["E", "500"],
    ["F", "600"],
  ] as const) {
    expect(await eurTrace.findByText(`Issuer ${who} · revenue`)).toBeVisible();
    expect(await eurTrace.findByText(new RegExp(`2025-Q4 · ${value} EUR millions`))).toBeVisible();
  }
  expect(eurTrace.queryByText(/USD/)).toBeNull();
  fireEvent.click(btn("Close"));
  return table;
}

afterEach(cleanup);
afterEach(vi.unstubAllGlobals);

it("W1/PR-12 empty selection: USD and EUR cohorts are refused on one raw axis, table and trace keep each unit", async () => {
  const { reqs } = mountView(cohortRows, [], respondRevenue);
  await chooseRawRevenueOnly(reqs);
  fireEvent.click(btn(/^Issuers:/));
  const issuers = within(screen.getByRole("group", { name: "Issuers" }));
  fireEvent.click(issuers.getByRole("button", { name: "Clear" }));
  await waitFor(() => {
    expect(reqs.at(-1)?.entities).toEqual([]);
  });
  const region = await chartRegion();
  const chart = within(region);
  // With no issuer selected the figure draws nothing (it asks for issuers), so no USD/EUR cohort
  // can reach one raw axis; the Table below keeps each unit.
  expect(await chart.findByText("Choose issuers to plot.")).toBeVisible();
  expect(region).not.toHaveTextContent("€");
  expect(chart.queryByRole("img", { name: /Revenue.*chart$/ })).toBeNull();
  expect(chart.queryAllByTestId("cohort-iqr-band")).toHaveLength(0);
  await expectCohortsKeepTheirOwnUnitAndPeriod();
}, 15_000);

it("W1/PR-12 combined revenue-and-margin template, empty selection: refused on one raw axis, table and trace keep each unit", async () => {
  const { reqs } = mountView(cohortRows, [], respondRevenue);
  await chartRegion();
  fireEvent.click(btn(/^Issuers:/));
  const issuers = within(screen.getByRole("group", { name: "Issuers" }));
  fireEvent.click(issuers.getByRole("button", { name: "Clear" }));
  set("Chart template", "Revenue Bars + Margin Line");
  await waitFor(() => {
    expect(reqs.at(-1)?.entities).toEqual([]);
    expect(reqs.at(-1)?.metrics).toEqual(["revenue", "ebitda_margin"]);
  });
  const region = await chartRegion();
  const chart = within(region);
  expect(await chart.findByText("Choose issuers to plot.")).toBeVisible();
  expect(region).not.toHaveTextContent("€");
  expect(chart.queryAllByTestId("cohort-iqr-band")).toHaveLength(0);
  await expectCohortsKeepTheirOwnUnitAndPeriod();
}, 15_000);

it("W1/PR-12 selected USD issuer with an EUR cohort in another period: no EUR on the USD axis, table keeps both cohorts", async () => {
  const { reqs } = mountView(cohortRows, ["a"], respondRevenue);
  await chooseRawRevenueOnly(reqs);
  const region = await chartRegion();
  // The EUR cohort never reaches the chart: no € anywhere, and at most the one USD band.
  expect(region).not.toHaveTextContent("€");
  expect(within(region).queryAllByTestId("cohort-iqr-band").length).toBeLessThan(2);
  const table = await expectCohortsKeepTheirOwnUnitAndPeriod();
  const issuer = within(table).getByRole("row", { name: /^Issuer A/ });
  expect(cellUnder(table, issuer, "FY24")).toHaveTextContent("$100m");
  // Missing stays missing: no zero, no carried value, no currency invented for FY25.
  expect(cellUnder(table, issuer, "FY25")).toHaveTextContent(/^–$/);
});

it("W1/PR-12 Revenue Bars + Margin Line: the EUR cohort is not drawn on the USD revenue axis and the table keeps it", async () => {
  const { reqs } = mountView(cohortRows, ["a"], respondRevenue);
  await chartRegion();
  set("Chart template", "Revenue Bars + Margin Line");
  await waitFor(() => {
    expect(reqs.at(-1)?.metrics).toEqual(["revenue", "ebitda_margin"]);
    expect(reqs.at(-1)?.entities).toEqual(["a"]);
  });
  const region = await chartRegion();
  expect(region).not.toHaveTextContent("€");
  expect(within(region).queryAllByTestId("cohort-iqr-band").length).toBeLessThan(2);
  const table = await expectCohortsKeepTheirOwnUnitAndPeriod();
  const revenue = within(table).getByRole("row", { name: /^Issuer A Revenue/ });
  expect(cellUnder(table, revenue, "FY24")).toHaveTextContent("$100m");
  expect(cellUnder(table, revenue, "FY25")).toHaveTextContent(/^–$/);
});

it("W4: a single observation shows its period and value with no change, while a multi-year issuer keeps endpoints and change", async () => {
  const rowA = { key: "a", name: "Alpha" };
  const rowB = { key: "b", name: "Beta" };
  const metric = "net_debt_to_ebitda";
  const alpha = line("a", metric, ["2.00", "2.50", "3.00"], ["x", "x", "x"]);
  const beta = line("b", metric, [null, "4.20", null], [null, "x", null]);
  mountView([rowA, rowB], ["a", "b"], () => ({
    periods: [FY23, FY24, FY25],
    anchorPeriod: null,
    series: [alpha, beta],
  }));
  const summary = within(await screen.findByRole("list", { name: "Series summary" }));

  const betaRow = summary.getByText("Beta").closest("li");
  expect(betaRow).not.toBeNull();
  const b = within(betaRow as HTMLElement);
  expect(betaRow).toHaveTextContent("FY24");
  expect(betaRow).toHaveTextContent("4.20x");
  expect(betaRow).not.toHaveTextContent("FY23");
  expect(betaRow).not.toHaveTextContent("FY25");
  expect(betaRow).not.toHaveTextContent("–");
  expect(betaRow).not.toHaveTextContent(/unavailable/i);
  expect(b.queryByRole("img")).toBeNull();

  const alphaRow = summary.getByText("Alpha").closest("li");
  expect(alphaRow).not.toBeNull();
  const a = within(alphaRow as HTMLElement);
  expect(alphaRow).toHaveTextContent("FY23");
  expect(alphaRow).toHaveTextContent("2.00x");
  expect(alphaRow).toHaveTextContent("FY25");
  expect(alphaRow).toHaveTextContent("3.00x");
  expect(alphaRow).not.toHaveTextContent("FY24");
  expect(alphaRow).not.toHaveTextContent("2.50x");
  expect(a.getByRole("img", { name: /^FY23 to FY25: \+1\.00x, worse$/ })).toBeVisible();

  // The exact table keeps Beta's other periods missing.
  fireEvent.click(btn("Table"));
  const table = await screen.findByRole("table", { name: "Financial series" });
  const betaCells = within(table).getByRole("row", { name: /^Beta/ });
  expect(cellUnder(table, betaCells, "FY23")).toHaveTextContent(/^–$/);
  expect(cellUnder(table, betaCells, "FY24")).toHaveTextContent(/^4\.20x · stated$/);
  expect(cellUnder(table, betaCells, "FY25")).toHaveTextContent(/^–$/);
});
