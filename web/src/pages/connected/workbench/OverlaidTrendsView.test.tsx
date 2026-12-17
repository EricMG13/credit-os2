import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { TrendPlot } from "./TrendPlot";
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
    const percent = request.transform === "pct_change";
    const excluded = indexed && request.anchorPeriod === earlier;
    const dated = request.entities.length === 7 || indexed ? periods : periods.slice(1);
    const gap = !indexed && !percent && dated === periods;
    const interior = percent ? "FY:2025-Q3" : gap ? "FQ:2024-Q2" : "";
    const dates = interior ? [earlier, interior, ...periods.slice(1)] : dated;
    const rawValues = dated.length === 3 ? ["0", "5", "10"] : ["5", "10"];
    const scaled = indexed ? ["0.00", "100.00", "200.00"] : rawValues;
    const transformedValues = excluded ? [null, null, null] : scaled;
    const sample = (rawValues: (string | null)[], values = rawValues) => {
      return { rawValues, transformedValues: values, displayValues: values };
    };
    const sept = sample([null, "120", "125", "150"], [null, "-4", "0", "20"]);
    const dec = sample([null, null, "100", "102.549"], [null, null, "0", "2.55"]);
    const flat = sample([null, "100000", "100001"], [null, "100.0", "100.0"]);
    const series = request.entities.map((entity) => ({
      entity,
      metric,
      rawValues,
      transformedValues,
      displayValues: transformedValues.map((v) => (request.clip && v === "10" ? "8" : v)),
      units: dates.map(() => "x"),
      origins: dates.map(() => "computed"),
      note: excluded ? "Missing or non-positive anchor" : null,
      excludedFromTransform: excluded,
      traceId: "written",
      ...(percent && (entity === "G" ? sept : dec)),
      ...(indexed && !excluded && entity === "G" && flat),
      ...(gap && sample(["1.5", null, "1.8", "1.7"])),
    }));
    const auto = percent || indexed ? periods[1] : null;
    return envelope("R2", { periods: dates, anchorPeriod: request.anchorPeriod ?? auto, series });
  });
  render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Select E" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select F" }));
  click("Charts & compare");
  await waitFor(() => {
    expect(requests).toContain("R2");
  });
  expect(screen.queryByRole("img", { name: /Net leverage/ })).toBeNull();
  expect(screen.getByLabelText("Chart template")).toBeDisabled();
  const datedRows = rows.map(({ key }) => observation(key, "USD"));
  act(deliver.bind(null, query("R2", datedRows)));
  const chart = within(await screen.findByRole("region", { name: "Overlaid trends chart" }));
  expect(within(chart.getByRole("img", { name: /Net leverage/ })).getByText("FY24")).toBeVisible();
  expect(chart.getAllByTestId("cohort-iqr-band")).toHaveLength(3);
  expect(requests).toEqual(["R1", "R2"]);
  fireEvent.click(screen.getByRole("checkbox", { name: /P5.*P95 display clip/ }));
  const group = await screen.findByRole("group", { name: /Net leverage.*period inspection/ });
  const fy25 = within(group).getByRole("button", { name: "Inspect FY25" });
  const fy26 = within(group).getByRole("button", { name: "Inspect FY26" });
  act(fy25.focus.bind(fy25));
  fireEvent.keyDown(fy25, { key: "ArrowRight" });
  const tip = screen.getByRole("tooltip");
  expect(fy26).toHaveFocus();
  expect(fy26).toHaveAttribute("aria-describedby", tip.id);
  expect(within(tip).getAllByText("10.00x")).toHaveLength(2);
  expect(screen.getByRole("img", { name: /Net leverage.*chart/ })).toHaveTextContent("8.00x");
  expect(screen.getByTestId("hover-hairline")).toBeVisible();
  expect(document.body).not.toHaveTextContent(/\bcomputed\b/i);
  click("Trace FY24");
  const dialog = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(dialog).findAllByText(/2024-Q1 · 5/)).toHaveLength(7);
  for (const { key } of rows)
    expect(within(dialog).getByText("Issuer " + key + " · " + metric)).toBeVisible();
  click("Close");
  click("Data Table");
  expect(screen.getByRole("columnheader", { name: "FY24" })).toBeVisible();
  const earlyCell = screen.getByRole("button", { name: "Trace FY24" }).closest("td");
  expect(earlyCell).toHaveTextContent(/^Median 5\.00x · Q1 5\.00x · Q3 5\.00x · n = 7$/);
  expect(screen.getAllByText("5.00x")).toHaveLength(2);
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
  expect(legend.getAllByRole("listitem")).toHaveLength(8);
  expect(legend.getByText("Cohort median & IQR")).toBeVisible();
  expect(await screen.findByText("Q2-24", { selector: "svg text" })).toBeVisible();
  fireEvent.mouseEnter(screen.getByTestId("hit-column-1"));
  const gap = within(screen.getByTestId("trend-tooltip"));
  expect(gap.getByText("Q2-24")).toBeVisible();
  expect(gap.getAllByText("–")).toHaveLength(7);
  change("Transform", "pct_change");
  const worse = await screen.findByRole("img", { name: /^FY25 · Q4 to FY26: \+20\.0%, worse$/ });
  expect(worse).toBeVisible();
  expect(worse.closest("li")).not.toHaveTextContent("–4.0%");
  const [badge] = screen.getAllByRole("img", { name: /^FY25 · Q4 to FY26: \+2\.6%/ });
  expect(badge?.closest("li")).toHaveTextContent(/\+2\.6%\s*\+2\.6%/);
  change("Transform", "indexed_100");
  await screen.findByText("Base: FY25 = 100");
  const flat = screen.getByRole("img", { name: "FY25 to FY26: 0.0 Index" });
  expect(flat).toHaveAttribute("data-tone", "flat");
  expect(flat.querySelector("[data-arrow]")).toBeNull();
  expect(screen.getAllByTestId("cohort-iqr-band")).toHaveLength(3);
  click("Data Table");
  const region = screen.getByRole("region", { name: "Overlaid trends data table" });
  expect(region).toHaveAttribute("tabindex", "0");
  const first = within(within(region).getByRole("row", { name: /^Issuer A / }));
  for (const value of ["0.00", "100.00", "200.00"])
    expect(first.getByText(value + " Index")).toBeVisible();
  fireEvent.click(first.getByRole("button", { name: /^Trace/ }));
  const financial = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(financial).findByText("Published financial series")).toBeVisible();
  click("Close");
  change("Anchor period", earlier);
  expect(await screen.findAllByText(/Excluded at anchor: explicit zero/)).toHaveLength(7);
  click("Monitor");
  click(/Scope\*?$/);
  fireEvent.click(await screen.findByRole("option", { name: "Sector · Industrials" }));
  click("Charts & compare");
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
  fireEvent.click(await screen.findByRole("button", { name: "Charts & compare" }));
  expect(await screen.findByText("FY24 · Cohort band hidden (n = 2 < 3)")).toBeVisible();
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
  expect(screen.getByText("P5–P95 display clip active")).toBeVisible();
  click("Show controls");
  expect(screen.getByLabelText("Period kind")).toHaveValue("LTM");
});
it.each([
  ["pct_change", "2.55", "0.0%", "+2.6%"],
  ["pct_change", "0.04", "0.0%", "+<0.1%"],
  ["indexed_100", "120", "100.0", "140.0"],
  ["indexed", "120", "100.0", "140.0"],
] as const)("shares the %s combo scale for %s", (mode, value, base, tick) => {
  const first = mode === "pct_change" ? "0" : "100";
  const bar = { key: "R", name: "Bar", bars: true, values: [first, first === "0" ? value : "140"] };
  const line = { key: "M", name: "Margin", values: [first, value, value] };
  const dates = ["FY:2025-Q3", "FY:2025-Q4", "FY:2026E-Q4"];
  const opts = { caption: "Combo", periods: dates, bands: new Map<string, never>() };
  render(<TrendPlot {...opts} transform={mode} precision={1} lines={[bar, line]} showForecast />);
  const axis = within(screen.getByRole("img", { name: "Combo chart" }));
  for (const label of [base, tick, "FY25 · Q3", "FY26E"])
    expect(axis.getByText(label)).toBeVisible();
  expect(axis.getByTestId("baseline-rule")).toHaveAttribute("y1", "184");
  expect(axis.getByTestId("combo-bars").getAttribute("d")?.split(" ")[2]).toBe("184");
  const y = first === "100" ? "102" : "20";
  expect(axis.getByTestId("forecast-path").getAttribute("d")?.split(" ").at(-1)).toBe(y);
});

const MINUS = "\u2013";
it("measures every % Change row from the base period to the last observation", async () => {
  const dates = ["FY:2024-Q4", "FY:2025-Q4", "FY:2026-Q4"];
  const shapes: Record<string, [(string | null)[], (string | null)[]]> = {
    A: [
      [null, "125", "150"],
      [null, "0", "20"],
    ],
    B: [
      ["120", "125", "150"],
      ["-4", "0", "20"],
    ],
    C: [
      ["120", "150", "130"],
      ["-20", "0", "-13.33"],
    ],
  };
  vi.stubGlobal("fetch", (address: string, init?: RequestInit) => {
    if (address.startsWith("/connected/screens") || address === "/connected/watchlists")
      return new Response(null, { status: 404 });
    const route = address.split("/").at(-1);
    if (route === "meta") return envelope("R4", meta);
    const keys = ["A", "B", "C"];
    if (route === "query")
      return query(
        "R4",
        keys.map((key) => observation(key, "USD")),
      );
    const request = body(init);
    const series = request.entities.flatMap((entity) =>
      request.metrics.map((name) => {
        const [rawValues, transformedValues] = shapes[entity] ?? [[], []];
        const unit = name === "revenue" ? "USD millions" : "x";
        return {
          entity,
          metric: name,
          rawValues,
          transformedValues,
          displayValues: transformedValues,
          units: dates.map(() => unit),
          origins: dates.map(() => "computed"),
          note: null,
          excludedFromTransform: false,
          traceId: "written",
        };
      }),
    );
    return envelope("R4", { periods: dates, anchorPeriod: dates[1], series });
  });
  render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("button", { name: "Charts & compare" }));
  fireEvent.click(await screen.findByRole("button", { name: /^Metrics:/ }));
  fireEvent.click(
    within(screen.getByRole("group", { name: "Metrics" })).getByRole("checkbox", {
      name: "Revenue",
    }),
  );
  change("Transform", "pct_change");
  await screen.findByText("Base: FY25 = 0.0%");
  const expected = [
    ["Net leverage", "A", "+20.0%, worse", "worse", "up"],
    ["Net leverage", "B", "+20.0%, worse", "worse", "up"],
    ["Net leverage", "C", MINUS + "13.3%, better", "better", "down"],
    ["Revenue", "A", "+20.0%, better", "better", "up"],
    ["Revenue", "B", "+20.0%, better", "better", "up"],
    ["Revenue", "C", MINUS + "13.3%, worse", "worse", "down"],
  ] as const;
  for (const [metricName, key, text, rowTone, arrow] of expected) {
    const list = screen.getByRole("list", { name: metricName + " · % series summary" });
    const row = within(list)
      .getByText("Issuer " + key)
      .closest("li");
    expect(row).not.toBeNull();
    const badge = within(row as HTMLElement).getByRole("img", { name: "FY25 to FY26: " + text });
    expect(badge).toHaveAttribute("data-tone", rowTone);
    expect(badge.querySelector("[data-arrow]")).toHaveAttribute("data-arrow", arrow);
    if (key !== "A") {
      expect(row).not.toHaveTextContent("FY24");
      expect(row).not.toHaveTextContent(MINUS + "4.0%");
      expect(row).not.toHaveTextContent(MINUS + "20.0%");
    }
  }
}, 15_000);
