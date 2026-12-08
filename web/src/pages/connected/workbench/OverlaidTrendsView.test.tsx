import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { trendCohort } from "./trendsHelpers";
import type { QueryRow, SeriesRequest } from "./workbenchTypes";
const metric = "net_debt_to_ebitda";
const earlier = "FY:2024-Q1";
const periods = [earlier, "FY:2025-Q4", "FY:2026-Q4"];
const rows = "ABCDEFG".split("").map((key) => ({ key, name: key }));
function observation(key: string, currency: string, value = "5", base = value): QueryRow {
  const ratios = periods.map((period) => {
    const cohort_key = [...period.split(":"), "group", "multiple", currency];
    const written = { origin: "stated", note: null, gap_reason: null } as const;
    const cell = { ...written, metric, value: period === earlier ? value : base, unit: "x" };
    return [period, { [metric]: { ...cell, cohort_key, period_label: period } }] as const;
  });
  return { key, name: "Issuer " + key, ratios: Object.fromEntries(ratios) };
}
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const body = (init?: RequestInit) =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as SeriesRequest;
const envelope = (snapshotRevision: string, data: object) =>
  Response.json({ schemaVersion: 2, snapshotRevision, data, warnings: [] });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
afterEach(cleanup);
afterEach(vi.unstubAllGlobals);
const meta = {
  totalCount: 7,
  periods,
  runStates: [],
  runSectors: ["Industrials"],
  taxonomy: { l1: [], l2: [], deskGroup: [] },
  portfolios: [],
  recReferences: [],
  watchlists: [],
};
const query = (rev: string, rows: QueryRow[]) =>
  envelope(rev, { rows, totalCount: rows.length, excludedCounts: {} });
it("pins retries and traces, preserves early bands and zero, and falls back after a scope change", async () => {
  let deliver!: (value: Response) => void;
  const cohort = new Promise<Response>((resolve) => {
    deliver = resolve;
  });
  const requests: string[] = [];
  let sectorEntities: string[] | undefined;
  vi.stubGlobal("fetch", async (address: string, init?: RequestInit) => {
    const route = address.split("/").at(-1);
    if (address.startsWith("/connected/screens") || address === "/connected/watchlists")
      return new Response(null, { status: 404 });
    if (route === "meta") return envelope("R1", meta);
    if (route?.startsWith("written?")) {
      const { searchParams } = new URL(address, "https://test.invalid");
      expect(searchParams.get("snapshotRevision")).toBe("R2");
      const formula = "Published financial series";
      return envelope("R2", { formula, operands: [], totalOperands: 0 });
    }
    const request = body(init);
    const rev = request.snapshotRevision;
    if (route === "query" && request.scope?.kind === "sector") return query("R2", rows.slice(0, 4));
    if (route === "query") return rev === "R2" ? await cohort : query("R1", rows);
    if (request.scope?.kind === "sector") sectorEntities = request.entities;
    requests.push(rev ?? "");
    const keys =
      "anchorPeriod clip entities metrics periodKind recommendationReference scope snapshotRevision transform";
    expect(Object.keys(request).sort().join(" ")).toBe(keys);
    expect(request.metrics).toEqual([metric]);
    if (rev === "R1") {
      expect(request.entities).toEqual(["E", "F"]);
      return Response.json({ error: "snapshot_expired", currentRevision: "R2" }, { status: 410 });
    }
    const indexed = request.transform === "indexed_100";
    const excluded = indexed && request.anchorPeriod === earlier;
    const dated = request.entities.length === 7 || indexed ? periods : periods.slice(1);
    const rawValues = dated.length === 3 ? ["0", "5", "10"] : ["5", "10"];
    const scaled = indexed ? ["0.00", "100.00", "200.00"] : rawValues;
    const transformedValues = excluded ? [null, null, null] : scaled;
    const series = request.entities.map((entity) => ({
      entity,
      metric,
      rawValues,
      transformedValues,
      displayValues: transformedValues,
      units: dated.map(() => "x"),
      origins: dated.map(() => "computed"),
      note: excluded ? "Missing or non-positive anchor" : null,
      excludedFromTransform: excluded,
      traceId: "written",
    }));
    const anchorPeriod = indexed ? (request.anchorPeriod ?? periods[1]) : null;
    return envelope("R2", { periods: dated, anchorPeriod, series });
  });
  render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select E" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select F" }));
  click("Charts & Compare");
  await waitFor(() => {
    expect(requests).toContain("R2");
  });
  expect(screen.queryByRole("img", { name: /Net leverage/ })).toBeNull();
  expect(screen.getByLabelText("Chart template")).toBeDisabled();
  const datedRows = rows.map(({ key }) => observation(key, "USD"));
  act(deliver.bind(null, query("R2", datedRows)));
  const chart = within(await screen.findByRole("region", { name: "Overlaid trends chart" }));
  expect(chart.getByText("2024-Q1")).toBeVisible();
  expect(chart.getAllByTestId("cohort-iqr-band")).toHaveLength(3);
  expect(requests).toEqual(["R1", "R2"]);
  click("Trace 2024-Q1");
  const dialog = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(dialog).findAllByText(/2024-Q1 · 5/)).toHaveLength(7);
  for (const { key } of rows)
    expect(within(dialog).getByText("Issuer " + key + " · " + metric)).toBeVisible();
  click("Close");
  click("Data Table");
  expect(screen.getByRole("columnheader", { name: "2024-Q1" })).toBeVisible();
  const earlyBand = /Median 5\.00x · Q1 5\.00x · Q3 5\.00x · n = 7.*Trace 2024-Q1/;
  expect(screen.getByRole("cell", { name: earlyBand })).toBeVisible();
  expect(screen.getAllByText("5.00x · computed")).toHaveLength(2);
  click("Chart");
  fireEvent.click(screen.getByRole("button", { name: /^Issuers:/ }));
  const issuerPopover = screen.getByRole("group", { name: "Issuers" });
  for (const checkbox of within(issuerPopover).getAllByRole<HTMLInputElement>("checkbox")) {
    if (!checkbox.checked) fireEvent.click(checkbox);
  }
  const paths = await screen.findAllByTestId("series-path");
  expect(paths).toHaveLength(7);
  expect(paths[0]?.getAttribute("d")).toMatch(/^M [^ML]+ M [^ML]+ L /);
  expect(paths[4]).toHaveAttribute("stroke-dasharray", "12 4");
  const attrs = ["stroke", "stroke-dasharray"];
  const encoding = paths.map((p) => attrs.map((k) => p.getAttribute(k)).join(":"));
  expect(new Set(encoding).size).toBe(7);
  const legend = within(screen.getByRole("list", { name: "Legend" }));
  expect(legend.getAllByRole("listitem")).toHaveLength(7);
  change("Transform", "indexed_100");
  await screen.findByText("Anchor period 2025-Q4");
  expect(screen.getAllByTestId("cohort-iqr-band")).toHaveLength(3);
  click("Data Table");
  const region = screen.getByRole("region", { name: "Overlaid trends data table" });
  expect(region).toHaveAttribute("tabindex", "0");
  const first = within(within(region).getByRole("row", { name: /^Issuer A / }));
  for (const value of ["0.00", "100.00", "200.00"])
    expect(first.getByText(value + " · Index · computed")).toBeVisible();
  fireEvent.click(first.getByRole("button", { name: "Trace" }));
  const financial = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(financial).findByText("Published financial series")).toBeVisible();
  click("Close");
  change("Anchor period", earlier);
  expect(await screen.findAllByText(/Excluded at anchor: explicit zero/)).toHaveLength(7);
  click("Monitor");
  click(/Scope\*?$/);
  fireEvent.click(await screen.findByRole("option", { name: "Sector · Industrials" }));
  click("Charts & Compare");
  await expect.poll(() => sectorEntities).toEqual(["A", "B", "C", "D"]);
}, 15_000);
it("suppresses incomplete and competing cohort keys in either order", () => {
  for (const group of ["  ", "USD USD", "USD USD USD GBP GBP GBP"]) {
    const input = group.split(" ").map((currency, i) => observation(String(i), currency));
    expect(trendCohort(input, metric, earlier)?.bucket).toBeFalsy();
    expect(trendCohort(input.reverse(), metric, earlier, periods[1])?.bucket).toBeFalsy();
  }
});
it("counts scientific-notation zeros in raw and indexed cohort statistics", () => {
  const sample = (s: string) => s.split(" ").map((v, i) => observation(String(i), "USD", v, "100"));
  const input = sample("100 200 300 0E-7 0E-7");
  for (const anchor of [undefined, periods[1]]) {
    const band = trendCohort(input, metric, earlier, anchor)?.bucket;
    expect(band).toMatchObject({ count: 5, median: "100" });
  }
  const scientific = sample("1.5e+3 -2.5E-4 0 NaN Infinity 1e999");
  const bounds = trendCohort(scientific, metric, earlier)?.bucket;
  expect(bounds).toMatchObject({ count: 3, q1: "-0.00025", median: "0", q3: "1500" });
});
it("sends all five templates and the financial controls to series, and explains sparse bands", async () => {
  let request: SeriesRequest | undefined;
  vi.stubGlobal("fetch", (address: string, init?: RequestInit) => {
    if (address.startsWith("/connected/screens") || address === "/connected/watchlists")
      return new Response(null, { status: 404 });
    if (address.endsWith("/meta")) return envelope("R3", meta);
    const sparse = [observation("A", "USD"), observation("B", "USD")];
    if (address.endsWith("/query")) return query("R3", sparse);
    request = body(init);
    return envelope("R3", { periods, series: [] });
  });
  render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("button", { name: "Charts & Compare" }));
  expect(await screen.findByText("2024-Q1 · Cohort band hidden (n = 2 < 3)")).toBeVisible();
  expect(screen.queryByTestId("cohort-iqr-band")).toBeNull();
  for (const [name, metrics] of [
    ["Leverage Path", [metric]],
    ["Gross & EBITDA Margin Progression", ["gross_margin", "ebitda_margin"]],
    ["FCF & Cash Conversion", ["fcf", "fcf_conversion"]],
    ["Trailing vs Forecast Leverage", [metric]],
    ["Revenue Bars + Margin Line", ["revenue", "ebitda_margin"]],
  ] as const) {
    change("Chart template", name);
    expect(request?.metrics).toEqual(metrics);
    expect(request?.entities).toEqual(name.startsWith("Revenue") ? ["A"] : ["A", "B"]);
    expect(request?.includeForecast ?? false).toBe(name === "Trailing vs Forecast Leverage");
  }
  change("Chart template", "Leverage Path");
  fireEvent.click(screen.getByRole("button", { name: /^Metrics:/ }));
  fireEvent.click(
    within(screen.getByRole("group", { name: "Metrics" })).getByRole("checkbox", {
      name: "Gross margin",
    }),
  );
  expect(request?.metrics).toEqual([metric, "gross_margin"]);
  for (const periodKind of ["FQ", "LTM"]) {
    change("Period kind", periodKind);
    expect(request?.periodKind).toBe(periodKind);
  }
  change("Transform", "pct_change");
  expect(request?.transform).toBe("pct_change");
  fireEvent.click(screen.getByRole("checkbox", { name: /P5.*P95 display clip/ }));
  expect(request?.clip).toBe(true);
  click("Hide controls");
  expect(screen.queryByRole("combobox", { name: "Period kind" })).toBeNull();
  expect(screen.getByText("Display-only clip")).toBeVisible();
  click("Show controls");
  expect(screen.getByLabelText("Period kind")).toHaveValue("LTM");
});
