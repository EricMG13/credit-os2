import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OverlaidTrendsView } from "./OverlaidTrendsView";
import { compactPeriodLabel } from "./trendsHelpers";
import type { QueryRow, SeriesPayload, SeriesRequest } from "./workbenchTypes";

const ctx = { scope: { kind: "all" as const }, recommendationReference: { kind: "none" as const } };
const FY24 = "FY:2024-Q4";
const FY = [FY24, "FY:2025-Q4"];
const rowA = { key: "a", name: "Alpha" };
const rowB = { key: "b", name: "Beta" };
type Origin = "stated" | "computed" | null;
const computed: Origin[] = ["computed", "computed"];
const mkLine = (
  entity: string,
  metric: string,
  vals: (string | null)[],
  unit: string | (string | null)[] = "x",
  rawValues = vals,
  origins: Origin[] = vals.map((v) => (v == null ? null : "stated")),
) => ({
  entity,
  metric,
  rawValues,
  transformedValues: vals,
  displayValues: vals,
  units: Array.isArray(unit) ? unit : vals.map((v) => (v == null ? null : unit)),
  origins,
  note: null,
  excludedFromTransform: false,
  traceId: `tr-${entity}-${metric}`,
});
const mkCell = (p: string, value: string) => ({
  metric: "net_debt_to_ebitda",
  period_label: p,
  value,
  unit: "x",
  origin: "stated" as const,
  cohort_key: [...p.split(":"), "group", "multiple", "USD"],
  note: null,
  gap_reason: null,
});
const res = (data: unknown) =>
  Promise.resolve(Response.json({ schemaVersion: 2, snapshotRevision: "R1", warnings: [], data }));
const tr = { formula: "Published series", operands: [], totalOperands: 0 };
function mountView(rows: QueryRow[], sel: string[], respond: (r: SeriesRequest) => SeriesPayload) {
  const reqs: SeriesRequest[] = [];
  const fetch = vi.fn((url: string, init?: RequestInit) => {
    if (url.startsWith("/connected/coverage/trace/")) return res(tr);
    const req = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as SeriesRequest;
    reqs.push(req);
    return res(respond(req));
  });
  vi.stubGlobal("fetch", fetch);
  const pinned = { snapshotRevision: "R1", cohortRevision: "R1", getRevision: () => "R1" };
  const props = { ...pinned, context: ctx, rows, selectedKeys: new Set(sel) };
  const { container } = render(<OverlaidTrendsView {...props} reloadRevision={() => false} />);
  return { container, reqs };
}
const set = (l: string, value: string) =>
  fireEvent.change(screen.getByLabelText(l), { target: { value } });
const btn = (name: string | RegExp) => screen.getByRole("button", { name });
afterEach(cleanup);
afterEach(vi.unstubAllGlobals);

it("AK-DG1: 2-period overlay, synced tooltip, hairline strip, zero detached links", async () => {
  const series = [
    mkLine("a", "net_debt_to_ebitda", ["1.50", "1.35"]),
    mkLine("b", "net_debt_to_ebitda", ["3.20", "3.60"]),
  ];
  mountView([rowA, rowB], ["a", "b"], () => ({ periods: FY, anchorPeriod: null, series }));
  expect(await screen.findAllByTestId("series-path")).toHaveLength(2);
  expect(screen.queryByTestId("paired-delta-card")).toBeNull();
  expect(document.querySelector("[data-cohort-notes]")).toBeNull();
  const col1 = screen.getByTestId("hit-column-1");
  fireEvent.mouseEnter(col1);
  const tip = screen.getByTestId("trend-tooltip");
  expect(tip).toHaveClass("shadow-2", "bg-surface-raised");
  expect(tip).toHaveTextContent(/FY25.*1\.35x.*3\.60x/);
  expect(tip.textContent).not.toMatch(/computed/i);
  if (tip.parentElement) fireEvent.mouseLeave(tip.parentElement);
  expect(screen.queryByTestId("trend-tooltip")).toBeNull();
  fireEvent.focus(col1);
  expect(screen.getByTestId("trend-tooltip")).toBeVisible();
  fireEvent.keyDown(col1, { key: "Escape" });
  expect(screen.queryByTestId("trend-tooltip")).toBeNull();
  const stripEl = screen.getByRole("list", { name: "Series summary" });
  expect(stripEl).toHaveClass("border-t", "divide-y", "border-border-hairline");
  const s = within(stripEl);
  expect(s.getByRole("img", { name: /–0\.15x, better/ })).toHaveAttribute("data-tone", "better");
  expect(s.getByRole("img", { name: /\+0\.40x, worse/ })).toHaveAttribute("data-tone", "worse");
  expect(s.getAllByRole("button", { name: /^Trace / })).toHaveLength(2);
});

it("AK-DG2: breaks missing FQ paths, shows – in tooltip, disambiguates FYEs", async () => {
  expect(compactPeriodLabel("FY:2024-Q4", ["FY:2024-Q4"])).toBe("FY24");
  expect(compactPeriodLabel("FY:2026-Q4E", ["FY:2026-Q4E"])).toBe("FY26E");
  expect(compactPeriodLabel("FY:2026E", ["FY:2026E"])).toBe("FY26E");
  const fyes = ["FY:2024-Q3", "FY:2024-Q4", "FY:2026-Q4E"];
  expect(fyes.map((p) => compactPeriodLabel(p, fyes))).toEqual(["FY24 · Q3", "FY24 · Q4", "FY26E"]);
  expect(compactPeriodLabel("FQ:2024-Q3", [])).toBe("Q3-24");
  expect(compactPeriodLabel("LTM:2026-Q3", [])).toBe("LTM Q3-26");
  expect(compactPeriodLabel("9M:2026-Q3", [])).toBe("9M Q3-26");
  mountView([rowA], ["a"], () => ({
    periods: ["FQ:2024-Q1", "FQ:2024-Q2", "FQ:2024-Q3", "FQ:2024-Q4"],
    anchorPeriod: null,
    series: [mkLine("a", "net_debt_to_ebitda", ["1.5", null, "1.8", "1.7"])],
  }));
  set("Period kind", "FQ");
  const path = await screen.findByTestId("series-path");
  expect(path.getAttribute("d")).toMatch(/^M [^ML]+ M [^ML]+ L [^ML]+$/);
  fireEvent.focus(screen.getByRole("button", { name: "Inspect Q2-24" }));
  expect(screen.getByTestId("trend-tooltip")).toHaveTextContent(/Q2-24.*–/);
});

it("AK-DG3: compact controls toggle + focus, single dot, combo & mixed units", async () => {
  const { container } = mountView([rowA], ["a"], (req) => {
    if (req.metrics.includes("revenue")) {
      const rev = mkLine("a", "revenue", ["100", "120"], "USD millions");
      const mgn = mkLine("a", "ebitda_margin", ["20.0", "22.5"], "%");
      return { periods: FY, anchorPeriod: null, series: [rev, mgn] };
    }
    if (req.metrics.includes("ebitda")) {
      const eb = mkLine("a", "ebitda", ["100", "240"], [null, "USD millions"]);
      return { periods: FY, anchorPeriod: null, series: [eb] };
    }
    const line = mkLine("a", "net_debt_to_ebitda", ["1.50"]);
    return { periods: [FY24], anchorPeriod: null, series: [line] };
  });
  const s = within(await screen.findByRole("list", { name: "Series summary" }));
  expect(s.getByText("1.50x")).toBeVisible();
  const plot = container.querySelector('svg[role="img"]');
  expect(plot?.querySelectorAll('[data-marker="circle"]').length).toBe(1);
  expect(s.queryByRole("img")).toBeNull();
  expect(s.getByRole("button", { name: "Trace Alpha" })).toHaveClass("size-8");
  const chartSec = screen.getByRole("region", { name: "Overlaid trends chart" }).closest("section");
  expect(chartSec).toHaveClass("@4xl:col-span-9");
  expect(screen.getByRole("heading", { name: "Controls" })).toBeVisible();
  const hideBtn = btn("Hide controls");
  expect(hideBtn).toHaveClass("size-8", "shadow-none", "rounded-ds-sm", "border-border-hairline");
  expect(hideBtn).toHaveAttribute("aria-expanded", "true");
  set("Period kind", "FQ");
  fireEvent.click(screen.getByRole("checkbox", { name: /P5–P95 display clip/ }));
  fireEvent.click(hideBtn);
  const showBtn = btn("Show controls");
  expect(showBtn).toHaveFocus();
  expect(showBtn).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("heading", { name: "Controls" })).toBeNull();
  expect(screen.getByTestId("active-controls-count")).toHaveTextContent("2 active");
  expect(showBtn.closest("section")).toHaveClass("col-span-12");
  expect(showBtn.closest("section")).not.toHaveClass("@4xl:col-span-9");
  fireEvent.click(showBtn);
  expect(btn("Hide controls")).toHaveFocus();
  set("Chart template", "Revenue Bars + Margin Line");
  const cs = within(await screen.findByRole("list", { name: "Series summary" }));
  for (const t of ["Revenue", "+$20m", "EBITDA margin", "+250bps"]) {
    expect(cs.getByText(t)).toBeVisible();
  }
  set("Chart template", "Leverage Path");
  fireEvent.click(btn(/^Metrics:/));
  const mPop = screen.getByRole("group", { name: "Metrics" });
  fireEvent.click(within(mPop).getByRole("checkbox", { name: "EBITDA" }));
  fireEvent.click(within(mPop).getByRole("checkbox", { name: "Net leverage" }));
  const mixed = within(await screen.findByRole("list", { name: "Series summary" }));
  expect(await mixed.findByText("–")).toBeVisible();
});

it("AK-DG4: % Change baseline, 1-dp no-space %, directional badges, Segmented", async () => {
  mountView([rowA, rowB], ["a", "b"], (req) => {
    if (req.transform !== "pct_change") return { periods: [], anchorPeriod: null, series: [] };
    if (req.metrics[0] === "revenue") {
      const a = mkLine("a", "revenue", ["0", "12.5"], "USD millions", ["100", "112.5"], computed);
      const b = mkLine("b", "revenue", ["0", "-4.2"], "USD millions", ["100", "95.8"], computed);
      return { periods: FY, anchorPeriod: FY24, series: [a, b] };
    }
    const lev = mkLine("a", "net_debt_to_ebitda", ["0", "10.0"], "x", ["2.00", "2.20"], computed);
    return { periods: FY, anchorPeriod: FY24, series: [lev] };
  });
  set("Transform", "pct_change");
  expect(await screen.findByText("Base: FY24 = 0.0%")).toBeVisible();
  expect(screen.getByTestId("baseline-rule")).toHaveAttribute("stroke-dasharray", "4 3");
  expect(screen.getByRole("group", { name: "Chart presentation" })).toBeVisible();
  const leverage = screen.getByRole("img", { name: /\+10\.0%, worse/ });
  expect(leverage).toHaveAttribute("data-tone", "worse");
  set("Chart template", "FCF & Cash Conversion");
  fireEvent.click(btn(/Metrics/));
  const pop = screen.getByRole("group", { name: "Metrics" });
  for (const l of ["Revenue", "Free cash flow", "FCF conversion"]) {
    fireEvent.click(within(pop).getByRole("checkbox", { name: l }));
  }
  const better = await screen.findByRole("img", { name: /\+12\.5%, better/ });
  expect(better).toHaveAttribute("data-tone", "better");
  const strip = screen.getByRole("list", { name: "Series summary" });
  expect(strip.textContent).not.toContain("0.0% →");
  expect(strip.textContent).not.toMatch(/ %|computed/i);
  const worse = within(strip).getByRole("img", { name: /–4\.2%, worse/ });
  expect(worse).toHaveAttribute("data-tone", "worse");
  fireEvent.click(btn("Data Table"));
  const tableEl = screen.getByRole("table", { name: "Financial series" });
  const tbl = within(tableEl);
  expect(tbl.getAllByText("0.0%")).toHaveLength(2);
  expect(tbl.getByText("12.5%")).toBeVisible();
  expect(tbl.getByText("(4.2%)")).toBeVisible();
  expect(tableEl.textContent).not.toMatch(/computed/i);
});

it("AK-DG5: Indexed (100) baseline, Base subtitle, TraceButton, drawer only", async () => {
  const rows: QueryRow[] = ["a", "b", "c", "d", "e"].map((key, idx) => ({
    key,
    name: `Issuer ${key.toUpperCase()}`,
    ratios: {
      "FY:2024-Q4": { net_debt_to_ebitda: mkCell("FY:2024-Q4", String(2 + idx)) },
      "FY:2025-Q4": { net_debt_to_ebitda: mkCell("FY:2025-Q4", String(3 + idx)) },
    },
  }));
  const line = mkLine("a", "net_debt_to_ebitda", ["100.0", "150.0"], "x", ["2.0", "3.0"], computed);
  mountView(rows, ["a"], () => ({ periods: FY, anchorPeriod: FY24, series: [line] }));
  set("Transform", "indexed_100");
  expect(await screen.findByText("Base: FY24 = 100")).toBeVisible();
  expect(screen.getByTestId("baseline-rule")).toBeVisible();
  expect(document.body.textContent).not.toMatch(/computed/i);
  const traceBtn = btn("Trace FY24");
  expect(traceBtn).toHaveClass("size-8");
  fireEvent.click(traceBtn);
  const trace = await screen.findByRole("dialog", { name: "Trace" });
  expect(within(trace).getByText(/Cohort median and interquartile range · computed/)).toBeVisible();
});
it("AK-DG6: bounded Issuers popover, ChevronDown, search, cap, Clear+Escape, chips", async () => {
  const rows: QueryRow[] = Array.from({ length: 11 }, (_, i) => ({
    key: `r${String(i)}`,
    name: i === 0 ? "Alpha Credit" : i === 1 ? "Beta Holdings" : `Gamma ${String(i)}`,
  }));
  const response = { periods: [FY24], anchorPeriod: null, series: [] };
  const { reqs } = mountView(rows, ["r0", "r1"], () => response);
  await screen.findByRole("region", { name: "Overlaid trends chart" });
  const trigger = btn(/^Issuers:/);
  expect(trigger.textContent).not.toMatch(/[▼▲]/);
  expect(trigger.querySelector("svg")).not.toBeNull();
  expect(trigger).toHaveClass("focus-visible:outline-2");
  fireEvent.click(btn("Remove filter Alpha Credit"));
  expect(reqs.at(-1)?.entities).toEqual(["r1"]);
  fireEvent.click(trigger);
  const pop = screen.getByRole("group", { name: "Issuers" });
  expect(pop).toHaveClass("z-40 w-[300px] min-w-[280px] max-w-[340px] bg-surface-card");
  expect(pop).toHaveClass("border-border-subtle shadow-2");
  const search = within(pop).getByRole("searchbox", { name: "Search Issuers" });
  fireEvent.change(search, { target: { value: "beta" } });
  expect(within(pop).getAllByRole("checkbox")).toHaveLength(1);
  fireEvent.change(search, { target: { value: "" } });
  fireEvent.click(within(pop).getByRole("button", { name: "Select all" }));
  expect(reqs.at(-1)?.entities).toEqual(rows.slice(0, 10).map(({ key }) => key));
  expect(within(pop).getByText("10 of 11 (max 10)")).toBeVisible();
  expect(within(pop).getByRole("checkbox", { name: "Gamma 10" })).toBeDisabled();
  const last = within(pop).getByRole("checkbox", { name: "Gamma 9" });
  const chip = btn("Remove filter Alpha Credit");
  act(last.focus.bind(last));
  expect(last).toHaveFocus();
  act(chip.focus.bind(chip));
  expect(chip).toHaveFocus();
  expect(screen.queryByRole("group", { name: "Issuers" })).toBeNull();
  fireEvent.click(trigger);
  const reopened = within(screen.getByRole("group", { name: "Issuers" }));
  fireEvent.click(reopened.getByRole("button", { name: "Clear" }));
  expect(reopened.getByRole("searchbox", { name: "Search Issuers" })).toHaveFocus();
  expect(reqs.at(-1)?.entities).toEqual([]);
  expect(trigger).toHaveTextContent("Select issuers");
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("group", { name: "Issuers" })).toBeNull();
  expect(trigger).toHaveFocus();
});

const ownText = (el: Element) =>
  Array.from(el.childNodes)
    .filter((node) => node.nodeType === Node.TEXT_NODE)
    .map((node) => node.textContent ?? "")
    .join("");

it("U14-T01 no chosen issuers directs the reader to the issuer picker, not to missing observations", async () => {
  mountView([], [], () => ({ periods: [], anchorPeriod: null, series: [] }));
  await screen.findByRole("region", { name: "Overlaid trends chart" });
  expect(screen.queryByText(/No observations/i)).toBeNull();
  const prompts = screen
    .queryAllByText(/\b(?:choose|select|pick)\b.*\bissuers?\b/i)
    .filter((el) => !el.closest("button, fieldset, label"));
  expect(prompts.length).toBeGreaterThan(0);
});

it("U14-T01 guard: a chosen issuer with no eligible observation names the measure and keeps its selection", async () => {
  const { reqs } = mountView([rowA], ["a"], () => ({
    periods: FY,
    anchorPeriod: null,
    series: [mkLine("a", "net_debt_to_ebitda", [null, null])],
  }));
  expect(await screen.findByText(/Net leverage.*No observations/)).toBeVisible();
  expect(reqs.at(-1)?.entities).toEqual(["a"]);
});

it("U14-T01 a failed request shows the failure and a separate short Retry that repeats the same query", async () => {
  const bodies: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, init?: RequestInit) => {
      bodies.push(typeof init?.body === "string" ? init.body : "");
      return Promise.reject(new Error("Series service is down."));
    }),
  );
  const pinned = { snapshotRevision: "R1", cohortRevision: "R1", getRevision: () => "R1" };
  render(
    <OverlaidTrendsView
      {...pinned}
      context={ctx}
      rows={[rowA]}
      selectedKeys={new Set(["a"])}
      reloadRevision={() => false}
    />,
  );
  const failure = await screen.findByText(/Series service is down\./);
  expect(failure.closest("button")).toBeNull();
  const retry = screen.getByRole("button", { name: "Retry" });
  const before = bodies.length;
  fireEvent.click(retry);
  await vi.waitFor(() => {
    expect(bodies.length).toBeGreaterThan(before);
  });
  expect(bodies.at(-1)).toBe(bodies[0]);
});

it("U14-T01 the presentation switch reads Figure and Table", async () => {
  mountView([rowA], ["a"], () => ({
    periods: FY,
    anchorPeriod: null,
    series: [mkLine("a", "net_debt_to_ebitda", ["1.50", "1.35"])],
  }));
  await screen.findByRole("list", { name: "Series summary" });
  const switcher = within(screen.getByRole("group", { name: "Chart presentation" }));
  expect(switcher.getByRole("button", { name: "Figure" })).toBeVisible();
  expect(switcher.getByRole("button", { name: "Table" })).toBeVisible();
  expect(switcher.queryByRole("button", { name: "Data Table" })).toBeNull();
});

it("U14-T02 the series table keeps issuer and measure as row headers when panned", async () => {
  const series = [
    mkLine("a", "net_debt_to_ebitda", ["1.50", "1.35"]),
    mkLine("b", "net_debt_to_ebitda", ["3.20", "3.60"]),
  ];
  mountView([rowA, rowB], ["a", "b"], () => ({ periods: FY, anchorPeriod: null, series }));
  await screen.findAllByTestId("series-path");
  fireEvent.click(screen.getByRole("button", { name: /^(?:Table|Data Table)$/ }));
  const table = within(await screen.findByRole("table", { name: "Financial series" }));
  const heads = table.getAllByRole("rowheader").map((head) => head.textContent);
  expect(heads).toEqual(expect.arrayContaining(["Alpha", "Beta"]));
  expect(heads.filter((text) => text === "Net leverage").length).toBeGreaterThanOrEqual(2);
});

it("U14-T02 cohort median, Q1, Q3 and n are not one concatenated string", async () => {
  const rows: QueryRow[] = ["a", "b", "c", "d", "e"].map((key, idx) => ({
    key,
    name: `Issuer ${key.toUpperCase()}`,
    ratios: {
      "FY:2024-Q4": { net_debt_to_ebitda: mkCell("FY:2024-Q4", String(2 + idx)) },
      "FY:2025-Q4": { net_debt_to_ebitda: mkCell("FY:2025-Q4", String(3 + idx)) },
    },
  }));
  const line = mkLine("a", "net_debt_to_ebitda", ["2.0", "3.0"]);
  mountView(rows, ["a"], () => ({ periods: FY, anchorPeriod: null, series: [line] }));
  await screen.findAllByTestId("series-path");
  fireEvent.click(screen.getByRole("button", { name: /^(?:Table|Data Table)$/ }));
  const band = (await screen.findByRole("rowheader", { name: "Cohort band" })).closest("tr");
  if (!band) throw new Error("Missing Cohort band row");
  for (const word of ["Median", "Q1", "Q3"]) expect(band.textContent).toContain(word);
  for (const el of Array.from(band.querySelectorAll("*"))) {
    const own = ownText(el);
    const tokens = [/Median/, /Q1/, /Q3/, /\bn\s*=/].filter((token) => token.test(own));
    expect(tokens.length).toBeLessThanOrEqual(1);
  }
});

it("U14-T02 the RV history chart states its observation window without infrastructure words", async () => {
  mountView([rowA], ["a"], (req) => ({
    periods: FY,
    anchorPeriod: null,
    series: [mkLine("a", "net_debt_to_ebitda", ["1.50", "1.35"])],
    rvHistory: req.rvOverlay
      ? [
          {
            entity: "",
            id: "bid",
            instrumentId: "",
            label: "Alpha · Bid",
            unit: "pts",
            points: [
              { date: "2026-11-01", value: "90", dateSource: "workbook_cell" as const },
              { date: "2026-11-05", value: "92", dateSource: "workbook_cell" as const },
            ],
          },
        ]
      : [],
  }));
  await screen.findByRole("list", { name: "Series summary" });
  set("RV overlay", "Bid");
  const figure = (await screen.findByRole("img", { name: /Stored RV history/ })).closest("figure");
  if (!figure) throw new Error("Missing RV history figure");
  expect(figure.textContent).not.toMatch(/cohort snapshot|elapsed-day|snapshot/i);
  const prose = Array.from(figure.querySelectorAll("figcaption, p")).map(
    (el) => el.textContent ?? "",
  );
  const window = /2026-11-01\s*(?:to|–|—|-)\s*2026-11-05/u;
  expect(prose.some((text) => window.test(text))).toBe(true);
});
