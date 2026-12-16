import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OverlaidTrendsView } from "./OverlaidTrendsView";
import { compactPeriodLabel } from "./trendsHelpers";
import type { QueryRow, SeriesPayload, SeriesRequest } from "./workbenchTypes";

const ctx = { scope: { kind: "all" as const }, recommendationReference: { kind: "none" as const } };
const FY24 = "FY:2024-Q4";
const FY = [FY24, "FY:2025-Q4"];
const rowA = { key: "a", name: "Alpha" };
const rowB = { key: "b", name: "Beta" };
const mkLine = (
  entity: string,
  metric: string,
  vals: (string | null)[],
  unit: string | (string | null)[] = "x",
  rawValues = vals,
  origins: ("stated" | "computed" | null)[] = vals.map((v) => (v == null ? null : "stated")),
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
function mountView(rows: QueryRow[], sel: string[], respond: (r: SeriesRequest) => SeriesPayload) {
  const reqs: SeriesRequest[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      if (url.startsWith("/connected/coverage/trace/")) {
        const d = { formula: "Published series", operands: [], totalOperands: 0 };
        const body = { schemaVersion: 2, snapshotRevision: "R1", warnings: [], data: d };
        return Promise.resolve(Response.json(body));
      }
      const req = JSON.parse(typeof init?.body === "string" ? init.body : "{}") as SeriesRequest;
      reqs.push(req);
      const data = respond(req);
      return Promise.resolve(
        Response.json({ schemaVersion: 2, snapshotRevision: "R1", warnings: [], data }),
      );
    }),
  );
  render(
    <OverlaidTrendsView
      context={ctx}
      snapshotRevision="R1"
      cohortRevision="R1"
      getRevision={() => "R1"}
      reloadRevision={() => false}
      rows={rows}
      selectedKeys={new Set(sel)}
    />,
  );
  return reqs;
}
const set = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const btn = (name: string | RegExp) => screen.getByRole("button", { name });
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("AK-DG1: 2-period overlay, synced tooltip, hairline strip, zero detached links", async () => {
  mountView([rowA, rowB], ["a", "b"], () => ({
    periods: FY,
    anchorPeriod: null,
    series: [
      mkLine("a", "net_debt_to_ebitda", ["1.50", "1.35"]),
      mkLine("b", "net_debt_to_ebitda", ["3.20", "3.60"]),
    ],
  }));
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
  const path = await screen.findByTestId("series-path");
  expect(path.getAttribute("d")).toMatch(/^M [^ML]+ M [^ML]+ L [^ML]+$/);
  fireEvent.focus(screen.getByTestId("hit-column-1"));
  expect(screen.getByTestId("trend-tooltip")).toHaveTextContent(/Q2-24.*–/);
});

it("AK-DG3: compact controls toggle, single dot, combo & mixed units", async () => {
  mountView([rowA], ["a"], (req) => {
    if (req.metrics.includes("revenue")) {
      return {
        periods: FY,
        anchorPeriod: null,
        series: [
          mkLine("a", "revenue", ["100", "120"], "USD millions"),
          mkLine("a", "ebitda_margin", ["20.0", "22.5"], "%"),
        ],
      };
    }
    if (req.metrics.includes("ebitda")) {
      return {
        periods: FY,
        anchorPeriod: null,
        series: [mkLine("a", "ebitda", ["100", "240"], [null, "USD millions"])],
      };
    }
    return {
      periods: [FY24],
      anchorPeriod: null,
      series: [mkLine("a", "net_debt_to_ebitda", ["1.50"])],
    };
  });
  await screen.findByText("1.50x");
  expect(document.querySelector('[data-marker="circle"]')).not.toBeNull();
  const s = within(screen.getByRole("list", { name: "Series summary" }));
  expect(s.queryByRole("img")).toBeNull();
  expect(s.getByRole("button", { name: "Trace Alpha" })).toHaveClass("size-8");
  const hideBtn = btn("Hide controls");
  expect(hideBtn).toHaveClass("size-8", "shadow-none", "rounded-ds-sm", "border-border-hairline");
  expect(hideBtn).toHaveAttribute("aria-expanded", "true");
  set("Period kind", "FQ");
  fireEvent.click(screen.getByRole("checkbox", { name: /P5–P95 display clip/ }));
  fireEvent.click(hideBtn);
  const showBtn = btn("Show controls");
  expect(showBtn).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByTestId("active-controls-count")).toHaveTextContent("2 active");
  expect(showBtn.closest("section")).toHaveClass("col-span-12");
  fireEvent.click(showBtn);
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
  const mixedStrip = within(screen.getByRole("list", { name: "Series summary" }));
  expect(await mixedStrip.findByText("–")).toBeVisible();
});

it("AK-DG4: % Change baseline, 1-dp no-space %, directional badges, Segmented", async () => {
  const cmp: ("computed" | null)[] = ["computed", "computed"];
  mountView([rowA, rowB], ["a", "b"], (req) => {
    if (req.transform !== "pct_change") return { periods: [], anchorPeriod: null, series: [] };
    if (req.metrics[0] === "revenue") {
      return {
        periods: FY,
        anchorPeriod: FY24,
        series: [
          mkLine("a", "revenue", ["0", "12.5"], "USD millions", ["100", "112.5"], cmp),
          mkLine("b", "revenue", ["0", "-4.2"], "USD millions", ["100", "95.8"], cmp),
        ],
      };
    }
    return {
      periods: FY,
      anchorPeriod: FY24,
      series: [mkLine("a", "net_debt_to_ebitda", ["0", "10.0"], "x", ["2.00", "2.20"], cmp)],
    };
  });
  set("Transform", "pct_change");
  expect(await screen.findByText("Base: FY24 = 0.0%")).toBeVisible();
  expect(screen.getByTestId("baseline-rule")).toHaveAttribute("stroke-dasharray", "4 3");
  expect(screen.getByRole("group", { name: "Chart presentation" })).toBeVisible();
  expect(screen.getByRole("img", { name: /\+10\.0%, worse/ })).toHaveAttribute(
    "data-tone",
    "worse",
  );
  set("Chart template", "FCF & Cash Conversion");
  fireEvent.click(btn(/Metrics/));
  const pop = screen.getByRole("group", { name: "Metrics" });
  for (const l of ["Revenue", "Free cash flow", "FCF conversion"]) {
    fireEvent.click(within(pop).getByRole("checkbox", { name: l }));
  }
  expect(await screen.findByRole("img", { name: /\+12\.5%, better/ })).toHaveAttribute(
    "data-tone",
    "better",
  );
  const strip = screen.getByRole("list", { name: "Series summary" });
  expect(strip.textContent).not.toContain("0.0% →");
  expect(strip.textContent).not.toMatch(/ %|computed/i);
  expect(within(strip).getByRole("img", { name: /–4\.2%, worse/ })).toHaveAttribute(
    "data-tone",
    "worse",
  );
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
  mountView(rows, ["a"], () => ({
    periods: FY,
    anchorPeriod: FY24,
    series: [
      mkLine("a", "net_debt_to_ebitda", ["100.0", "150.0"], "x", ["2.0", "3.0"], [
        "computed",
        "computed",
      ]),
    ],
  }));
  set("Transform", "indexed_100");
  expect(await screen.findByText("Base: FY24 = 100")).toBeVisible();
  expect(screen.getByTestId("baseline-rule")).toBeVisible();
  expect(document.body.textContent).not.toMatch(/computed/i);
  const traceBtn = btn("Trace FY24");
  expect(traceBtn).toHaveClass("size-8");
  fireEvent.click(traceBtn);
  const dialog = await screen.findByRole("dialog", { name: "Trace" });
  expect(
    within(dialog).getByText(/Cohort median and interquartile range · computed/),
  ).toBeVisible();
});

it("AK-DG6: bounded Issuers popover, ChevronDown, search, Select all/Clear, chips", async () => {
  const rows: QueryRow[] = [
    { key: "a", name: "Alpha Credit" },
    { key: "b", name: "Beta Holdings" },
    { key: "c", name: "Gamma Corp" },
  ];
  const reqs = mountView(rows, ["a", "b"], () => ({
    periods: [FY24],
    anchorPeriod: null,
    series: [],
  }));
  await screen.findByRole("region", { name: "Overlaid trends chart" });
  const trigger = btn(/^Issuers:/);
  expect(trigger.textContent).not.toMatch(/[▼▲]/);
  expect(trigger.querySelector("svg")).not.toBeNull();
  expect(trigger).toHaveClass("focus-visible:outline-2");
  fireEvent.click(btn("Remove filter Alpha Credit"));
  expect(reqs.at(-1)?.entities).toEqual(["b"]);
  fireEvent.click(trigger);
  const pop = screen.getByRole("group", { name: "Issuers" });
  expect(pop).toHaveClass(
    "w-[300px]",
    "min-w-[280px]",
    "max-w-[340px]",
    "bg-surface-card",
    "border-border-subtle",
    "shadow-2",
  );
  const search = within(pop).getByRole("searchbox", { name: "Search Issuers" });
  fireEvent.change(search, { target: { value: "gamma" } });
  expect(within(pop).getAllByRole("checkbox")).toHaveLength(1);
  fireEvent.change(search, { target: { value: "" } });
  fireEvent.click(within(pop).getByRole("button", { name: "Select all" }));
  expect(reqs.at(-1)?.entities).toEqual(["a", "b", "c"]);
  fireEvent.click(within(pop).getByRole("button", { name: "Clear" }));
  expect(reqs.at(-1)?.entities).toEqual([]);
});
