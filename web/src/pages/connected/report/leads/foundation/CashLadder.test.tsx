// Expected values are written out by hand from the retained TransDigm CP-1 handoffs (accepted
// FY2024, relative value draft 1 single period FY2024, distressed draft 1; outdated evidence:
// shape and scope only), not computed by the code under test. The three-period case and the
// edited cells are mutations of the accepted handoff (fixtures/mutations.ts), not real handoffs.
// The ladder is the handoff's own stated rows (ruling i): no plug, no invented end level, no sum.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { containsReference, evidencePath, type OutputEntry } from "../../../publishedReport";
import { expectNote, openSources, sourceControls } from "../fixtures/sourceNote";
import { cp1Entry, distressedCp1Entry, leadProps, relativeValueCp1Entry } from "../fixtures/load";
import { fixtureEntry } from "../markdown.fixture";
import { dropTable, edited, setLabelled, threePeriodCp1 } from "../fixtures/mutations";
import { CashLadderTile } from "./CashLadder";
import { cashLadder } from "./foundationData";

afterEach(cleanup);

const CASH = "T4.5 Cash flow statement";

function draw(entry: OutputEntry) {
  render(<CashLadderTile lead={leadProps(entry)} />);
  const tile = screen.getByRole("region", { name: "Cash conversion" });
  const all = (selector: string) => [...tile.querySelectorAll(selector)];
  return { tile, all, svg: tile.querySelector("svg[role='img']") };
}

const num = (element: Element | undefined, name: string) => Number(element?.getAttribute(name));
const spans = (elements: Element[]) =>
  elements.map((bar) => [
    bar.getAttribute("data-label"),
    num(bar, "data-from"),
    num(bar, "data-to"),
  ]);
const parts = (tile: HTMLElement, part: string) =>
  [...tile.querySelectorAll(`[data-part="${part}"]`)].map((node) => node.textContent);

/** Row labels, each wrapped label's lines joined with a space. */
const labels = (tile: HTMLElement) =>
  [...tile.querySelectorAll('[data-part="label"]')].map((label) =>
    [...label.querySelectorAll("tspan")].map((line) => line.textContent).join(" "),
  );

function openTable(tile: HTMLElement) {
  fireEvent.click(within(tile).getByRole("button", { name: /Table view/ }));
  const table = within(tile).getByRole("table");
  const rows = within(table)
    .getAllByRole("row")
    .map((row) => [...row.querySelectorAll("th, td")].map((cell) => cell.textContent));
  return rows;
}

/** The retained 2026 CP-1 `Financials and credit metrics` table shape, including source row lines. */
function withFinancialMetrics(
  entry: OutputEntry,
  rows: readonly [string, string, string, string?][],
): OutputEntry {
  const section = {
    heading: "Financials and credit metrics",
    level: 3,
    line: 69,
    blocks: [
      {
        type: "table",
        line: 69,
        headers: ["Measure", "FY2024", "FY2023", "Unit", "Basis", "Source"],
        rows: rows.map(([label, current, prior, unit = "USD millions"], at) => ({
          line: 71 + at,
          cells: [
            label,
            current,
            prior,
            unit,
            "Retained financial metric.",
            "TDG annual report, pages 122–123",
          ],
        })),
      },
    ],
  } as unknown as OutputEntry["sections"][number];
  return {
    ...entry,
    sections: [
      ...entry.sections.filter(
        (candidate) => candidate.heading !== "Financials and credit metrics",
      ),
      section,
    ],
  };
}

function withoutCashLevels(entry: OutputEntry) {
  return edited(entry, (table, heading) =>
    heading === CASH
      ? {
          ...table,
          rows: table.rows.filter(
            (row) =>
              !["Levered free cash flow", "Discretionary cash flow after distributions"].includes(
                row.cells[0] ?? "",
              ),
          ),
        }
      : table,
  );
}

/** Nothing the module did not write: no plug, no end level, no sum, no ratio. */
function expectNoPlug(tile: HTMLElement) {
  const text = `${tile.textContent} ${tile.querySelector("svg")?.getAttribute("aria-label") ?? ""}`;
  for (const banned of [
    /not itemised/i,
    /deriv/i,
    /\+360/,
    /÷/,
    /Other items/i,
    /after acquisitions/i,
    /2,347 \+ 2,038/,
    /2,505/,
  ])
    expect(text).not.toMatch(banned);
}

describe("cash ladder: the accepted CP-1, FY2024 bars and FY2023 beneath", () => {
  it("titles the tile plainly and names the periods in the kicker", () => {
    const { tile } = draw(cp1Entry());
    expect(within(tile).getByRole("heading", { level: 3 }).textContent).toBe("Cash conversion");
    expect(tile.textContent).toContain("Cash conversion · $m, FY24; FY23 beneath");
    // G-8: with notes, the one source control is a button that opens them.
    expect(sourceControls(tile)).toHaveLength(1);
    expect(sourceControls(tile)[0]).toBe(within(tile).getByRole("button", { name: /^Sources ·/ }));
  });

  it("draws each stated level from zero and each deduction from the bar above it, as written", () => {
    const { tile, all } = draw(cp1Entry());
    // Hand: 4,173 − 1,158 = 3,015; 3,015 − 539 = 2,476; 2,045 − 165 = 1,880;
    // 1,880 − 2,038 = −158; −158 − 2,347 = −2,505 (a bar end, never written).
    expect(spans(all("rect[data-bar]"))).toEqual([
      ["EBITDA (Adjusted)", 0, 4173],
      ["Cash Interest Paid", 4173, 3015],
      ["Cash taxes paid", 3015, 2476],
      ["Net Cash from Operating Activities", 0, 2045],
      ["Capital expenditures", 2045, 1880],
      ["Levered free cash flow", 0, 1880],
      ["Dividends and dividend equivalent payments", 1880, -158],
      ["Discretionary cash flow after distributions", 0, -158],
      ["Acquisition of businesses, net of cash acquired", -158, -2505],
    ]);
    // As written: "1158" paid prints "1,158", never "−1,158"; the module's own "−2,038" stays.
    expect(parts(tile, "value")).toEqual([
      "4,173",
      "1,158",
      "539",
      "2,045",
      "−165",
      "1,880",
      "−2,038",
      "−158",
      "−2,347",
    ]);
    expect(labels(tile)).toContain("Repurchases of common stock");
  });

  // L9. The module writes cash interest and taxes as positive amounts paid ("1158"): the figure
  // prints as written, the fall is geometry (the bar hangs left of the level above) and the row
  // label already says "paid".
  it("prints an amount the module wrote as paid without a sign it did not write", () => {
    const { tile } = draw(cp1Entry());
    expect(parts(tile, "value").slice(1, 3)).toEqual(["1,158", "539"]);
    expect(parts(tile, "prior-value").slice(1, 3)).toEqual(["1,160", "260"]);
    expect(tile.querySelector("svg[role=img]")?.getAttribute("aria-label")).toContain(
      "Cash Interest Paid 1,158",
    );
  });

  it("hangs a paid amount left of the level above although it writes no sign", () => {
    const { all } = draw(cp1Entry());
    const [, interest, taxes] = all("rect[data-bar]");
    expect([num(interest, "data-from"), num(interest, "data-to")]).toEqual([4173, 3015]);
    expect([num(taxes, "data-from"), num(taxes, "data-to")]).toEqual([3015, 2476]);
    expect(num(interest, "x") + num(interest, "width")).toBeCloseTo(
      num(all("rect[data-bar]")[0], "x") + num(all("rect[data-bar]")[0], "width"),
      6,
    );
  });

  it("says where the stated levels do not follow from the steps above, with no number", () => {
    const { tile } = draw(cp1Entry());
    // Hand: taxes end at 2,476 (4,173 − 1,158 − 539) and cash from operations is stated 2,045.
    // G-8: the note is read from the source control, not under the figure.
    expectNote(tile, "Levels as stated; the steps between them are not all stated.");
    expect(tile.textContent).not.toMatch(/431|plug/);
  });

  it("does not say it where every level follows from the steps above it", () => {
    // Hand: 4,173 − 1,158 − 539 = 2,476 (cash from operations); 2,476 − 165 = 2,311 (free cash flow).
    let entry = setLabelled(
      cp1Entry(),
      CASH,
      "Net Cash from Operating Activities",
      "FY2024",
      "2476",
    );
    entry = setLabelled(entry, CASH, "Levered free cash flow", "FY2024", "2311");
    const { tile } = draw(entry);
    expect(tile.textContent).not.toContain("Levels as stated");
  });

  it("is proportional: one scale for every bar, current and earlier", () => {
    const { all } = draw(cp1Entry());
    const bars = all("rect[data-bar]");
    const perUnit = num(bars[0], "width") / 4173;
    const sizes = [4173, 1158, 539, 2045, 165, 1880, 2038, 158, 2347];
    bars.forEach((bar, at) => {
      expect(num(bar, "width") / (sizes[at] ?? 1)).toBeCloseTo(perUnit, 6);
    });
    const prior = all("rect[data-prior]");
    expect(num(prior[0], "width") / 3395).toBeCloseTo(perUnit, 6);
    // The stated CFO level is drawn where it is stated, not where the deductions above reach.
    const [ebitda, , taxes, cfo] = bars;
    expect(num(cfo, "x")).toBeCloseTo(num(ebitda, "x"), 6);
    expect(num(cfo, "width")).toBeLessThan(num(taxes, "x"));
  });

  it("draws FY2023 beneath as thin bars with its stated figures, walking the same way", () => {
    const { tile, all } = draw(cp1Entry());
    // Hand: 3,395 − 1,160 = 2,235; 2,235 − 260 = 1,975; 1,375 − 139 = 1,236; 1,236 − 38 = 1,198;
    // 1,198 − 762 = 436.
    expect(
      all("rect[data-prior]").map((bar) => [
        bar.getAttribute("data-prior"),
        num(bar, "data-from"),
        num(bar, "data-to"),
      ]),
    ).toEqual([
      ["EBITDA (Adjusted)", 0, 3395],
      ["Cash Interest Paid", 3395, 2235],
      ["Cash taxes paid", 2235, 1975],
      ["Net Cash from Operating Activities", 0, 1375],
      ["Capital expenditures", 1375, 1236],
      ["Levered free cash flow", 0, 1236],
      ["Dividends and dividend equivalent payments", 1236, 1198],
      ["Discretionary cash flow after distributions", 0, 1198],
      ["Acquisition of businesses, net of cash acquired", 1198, 436],
    ]);
    expect(parts(tile, "prior-value")).toEqual([
      "3,395",
      "1,160",
      "260",
      "1,375",
      "−139",
      "1,236",
      "−38",
      "1,198",
      "−762",
    ]);
    expect(parts(tile, "legend-text")).toEqual(["FY24 level", "Decrease", "Not stated", "FY23"]);
  });

  it("draws the stated repurchase gap as the hatched slot with its reason, never dropped", () => {
    const { tile } = draw(cp1Entry());
    const reason = "— (FY2023 and FY2024)";
    expect(tile.querySelector(`[data-gap="${reason}"] rect`)).not.toBeNull();
    expect(parts(tile, "reason")).toEqual([reason]);
    expect(tile.querySelector('[data-step="Repurchases of common stock"]')).toBeNull();
  });

  it("joins a bar to the next only where the walk continues there", () => {
    const { tile } = draw(cp1Entry());
    const path = tile.querySelector("path.stroke-connector")?.getAttribute("d") ?? "";
    // EBITDA→interest→taxes, CFO→capex→FCF→dividends, after distributions→acquisitions: 6.
    // Not taxes→CFO (2,476 is not 2,045), nor across the repurchase gap.
    expect(path.match(/M/g)).toHaveLength(6);
  });

  it("reads every figure in its aria-label, the earlier in brackets", () => {
    const { svg } = draw(cp1Entry());
    expect(svg?.getAttribute("aria-label")).toBe(
      "Cash conversion, $m, FY24, FY23 in brackets: EBITDA (Adjusted) 4,173 (FY23 3,395), Cash Interest Paid 1,158, decrease (FY23 1,160), Cash taxes paid 539, decrease (FY23 260), Net Cash from Operating Activities 2,045 (FY23 1,375), Capital expenditures −165, decrease (FY23 −139), Levered free cash flow 1,880 (FY23 1,236), Dividends and dividend equivalent payments −2,038, decrease (FY23 −38), Repurchases of common stock not stated: — (FY2023 and FY2024), Discretionary cash flow after distributions −158 (FY23 1,198), Acquisition of businesses, net of cash acquired −2,347, decrease (FY23 −762). Axis starts at −4,000.",
    );
  });

  it("opens the table view from the button: every stated figure as written", () => {
    const { tile } = draw(cp1Entry());
    expect(openTable(tile)).toEqual([
      ["Step", "FY23", "FY24", "Kind"],
      ["EBITDA (Adjusted)", "3,395", "4,173", "Level"],
      ["Cash Interest Paid", "1,160", "1,158", "Deduction, as paid"],
      ["Cash taxes paid", "260", "539", "Deduction, as paid"],
      ["Net Cash from Operating Activities", "1,375", "2,045", "Level"],
      ["Capital expenditures", "−139", "−165", "Deduction, signed"],
      ["Levered free cash flow", "1,236", "1,880", "Level"],
      ["Dividends and dividend equivalent payments", "−38", "−2,038", "Deduction, signed"],
      ["Repurchases of common stock", "—", "—", "Deduction, signed"],
      ["Discretionary cash flow after distributions", "1,198", "−158", "Level"],
      ["Acquisition of businesses, net of cash acquired", "−762", "−2,347", "Deduction, signed"],
    ]);
  });

  it("writes no plug, no end level, no sum and no source reference", () => {
    const { tile } = draw(cp1Entry());
    expectNoPlug(tile);
    openTable(tile);
    expectNoPlug(tile);
    expect(containsReference(tile.textContent)).toBe(false);
    expect(tile.textContent).not.toMatch(/CP-1|T4\.5|C\d{2}/);
  });

  it("carries no note on how it is drawn, and no period list when both periods are drawn", () => {
    const { tile } = draw(cp1Entry());
    expect(tile.textContent).not.toContain("Each level is drawn from zero");
    expect(tile.textContent).not.toContain("Drawn:");
  });
});

describe("cash ladder: other real handoffs and mutations", () => {
  it("relative value, one period: bars only, no earlier ticks, its own label forms", () => {
    const { tile, all } = draw(relativeValueCp1Entry());
    expect(tile.textContent).toContain("Cash conversion · $m, FY24");
    expect(tile.textContent).not.toContain("beneath");
    expect(all("[data-prior]")).toHaveLength(0);
    expect(spans(all("rect[data-bar]"))).toEqual([
      ["EBITDA (Adjusted)", 0, 4173],
      ["Cash Interest Paid", 4173, 3015],
      ["Cash Taxes Paid", 3015, 2476],
      ["Net Cash from Operating Activities", 0, 2045],
      ["Capital expenditures", 2045, 1880],
      ["Free cash flow, levered after working capital", 0, 1880],
      ["Dividends and dividend equivalent payments", 1880, -158],
      ["Discretionary cash flow after dividends and equivalents", 0, -158],
      ["Acquisition of businesses, net of cash acquired", -158, -2505],
    ]);
    expect(parts(tile, "reason")).toEqual(["—"]);
    expect(parts(tile, "legend-text")).toEqual(["FY24 level", "Decrease", "Not stated"]);
    expect(openTable(tile)[0]).toEqual(["Step", "FY24", "Kind"]);
    expectNoPlug(tile);
  });

  it("reads only the retained exact cash metrics when the statements and KPI omit them", () => {
    const entry = withFinancialMetrics(withoutCashLevels(cp1Entry()), [
      ["Cash flow after capital expenditure", "1880", "1236"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
      ["Cash flow after capex before net cash interest", "3038", "2396"],
    ]);
    const data = cashLadder(entry);
    const fcf = data?.steps.find((step) => step.key === "fcf");
    const after = data?.steps.find((step) => step.key === "afterDistributions");
    expect(data?.line).toBe(71);
    expect(fcf).toMatchObject({
      label: "Cash flow after capital expenditure",
      stated: true,
      line: 71,
      values: [
        { label: "FY2023", cell: { kind: "number", text: "1236" }, line: 71 },
        { label: "FY2024", cell: { kind: "number", text: "1880" }, line: 71 },
      ],
    });
    expect(after).toMatchObject({
      label: "Discretionary cash flow after dividends and equivalents",
      stated: true,
      line: 72,
      values: [
        { label: "FY2023", cell: { kind: "number", text: "1198" }, line: 72 },
        { label: "FY2024", cell: { kind: "number", text: "-158" }, line: 72 },
      ],
    });
    const { tile, all } = draw(entry);
    expect(tile.textContent).toContain("Cash conversion · $m, FY24; FY23 beneath");
    // G-8: the source control is a button; the Evidence link is in its dialog.
    expect(openSources(tile).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      evidencePath("run", entry, 71),
    );
    expect(
      spans(all("rect[data-bar]")).filter(([label]) =>
        [
          "Cash flow after capital expenditure",
          "Discretionary cash flow after dividends and equivalents",
        ].includes(String(label)),
      ),
    ).toEqual([
      ["Cash flow after capital expenditure", 0, 1880],
      ["Discretionary cash flow after dividends and equivalents", 0, -158],
    ]);
  });

  it("reads the retained cash flow statement's unqualified Free cash flow label", () => {
    const entry = edited(cp1Entry(), (table, heading) =>
      heading === CASH
        ? {
            ...table,
            rows: table.rows.map((row) =>
              row.cells[0] === "Levered free cash flow"
                ? { ...row, cells: ["Free cash flow", ...row.cells.slice(1)] }
                : row,
            ),
          }
        : table,
    );
    const fcf = cashLadder(entry)?.steps.find((step) => step.key === "fcf");
    expect(fcf?.label).toBe("Free cash flow");
    expect(fcf?.values.map(({ cell }) => cell?.kind === "number" && cell.text)).toEqual([
      "1236",
      "1880",
    ]);
  });

  it("keeps the cash statement and KPI values ahead of financial-metric fallbacks", () => {
    const cashFirst = withFinancialMetrics(cp1Entry(), [
      ["Cash flow after capital expenditure", "9000", "8000"],
      ["Discretionary cash flow after dividends and equivalents", "7000", "6000"],
    ]);
    const cashFcf = cashLadder(cashFirst)?.steps.find((step) => step.key === "fcf");
    expect(cashFcf?.label).toBe("Levered free cash flow");
    expect(cashFcf?.values.map(({ cell }) => cell?.kind === "number" && cell.text)).toEqual([
      "1236",
      "1880",
    ]);

    const kpiFirst = withFinancialMetrics(distressedCp1Entry(), [
      ["Cash flow after capital expenditure", "9000", "8000"],
      ["Discretionary cash flow after dividends and equivalents", "7000", "6000"],
    ]);
    const kpiDcf = cashLadder(kpiFirst)?.steps.find((step) => step.key === "afterDistributions");
    expect(kpiDcf?.label).toBe("DCF after cash dividends and equivalents");
    expect(kpiDcf?.values.map(({ cell }) => cell?.kind === "number" && cell.text)).toEqual([
      "1198",
      "-158",
    ]);

    const dcfMetric = withFinancialMetrics(dropTable(distressedCp1Entry(), "T4.10 KPI dashboard"), [
      ["Cash flow after capital expenditure", "9000", "8000"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
    ]);
    const dcf = cashLadder(dcfMetric);
    expect(dcf?.steps.find((step) => step.key === "fcf")?.label).toBe("Levered free cash flow");
    expect(dcf?.steps.find((step) => step.key === "afterDistributions")?.line).toBe(72);
    expect(dcf?.line).toBe(72);
    const { tile } = draw(dcfMetric);
    // G-8: the source control is a button; the Evidence link is in its dialog.
    expect(openSources(tile).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      evidencePath("run", dcfMetric, 72),
    );
  });

  it("does not accept a similar metric label or an ambiguous metrics table", () => {
    const nearMiss = withFinancialMetrics(withoutCashLevels(cp1Entry()), [
      ["Cash flow after capex before net cash interest", "3038", "2396"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
    ]);
    const fcf = cashLadder(nearMiss)?.steps.find((step) => step.key === "fcf");
    expect(fcf?.stated).toBe(false);
    expect(fcf?.absent).toBe(
      "This page could not read free cash flow after capex in the cash flow statement, KPI dashboard, or financials and credit metrics.",
    );

    const oneTable = withFinancialMetrics(withoutCashLevels(cp1Entry()), [
      ["Cash flow after capital expenditure", "1880", "1236"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
    ]);
    const duplicate = oneTable.sections.find(
      (section) => section.heading === "Financials and credit metrics",
    );
    expect(duplicate).toBeDefined();
    const ambiguous = duplicate
      ? { ...oneTable, sections: [...oneTable.sections, duplicate] }
      : oneTable;
    expect(cashLadder(ambiguous)?.steps.find((step) => step.key === "fcf")?.absent).toBe(
      "This page could not read free cash flow after capex because the financials and credit metrics table appears more than once.",
    );
  });

  it("fails closed on duplicate exact metric rows and units outside the cash ladder", () => {
    const duplicate = withFinancialMetrics(withoutCashLevels(cp1Entry()), [
      ["Cash flow after capital expenditure", "1880", "1236"],
      ["Cash flow after capital expenditure", "1881", "1237"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
    ]);
    expect(cashLadder(duplicate)?.steps.find((step) => step.key === "fcf")?.absent).toBe(
      "This page could not read free cash flow after capex because more than one row of financials and credit metrics matches it.",
    );

    const euro = withFinancialMetrics(withoutCashLevels(cp1Entry()), [
      ["Cash flow after capital expenditure", "1880", "1236", "EUR millions"],
      ["Discretionary cash flow after dividends and equivalents", "-158", "1198"],
    ]);
    expect(cashLadder(euro)?.steps.find((step) => step.key === "fcf")?.absent).toBe(
      "This page could not read cash flow after capital expenditure because it is in another unit than the other rows.",
    );
  });

  it("distressed: its tax label as written; the after-distributions level read from its KPI dashboard", () => {
    const { tile, all } = draw(distressedCp1Entry());
    expect(spans(all("rect[data-bar]")).slice(0, 3)).toEqual([
      ["EBITDA (Adjusted)", 0, 4173],
      ["Cash Interest Paid", 4173, 3015],
      ["Cash taxes paid, net of refunds", 3015, 2476],
    ]);
    // The distressed draft states the after-distributions level only in its KPI dashboard (−158):
    // the data layer reads it from there, so it is drawn as a level, not a gap.
    expect(spans(all("rect[data-bar]")).slice(3)).toEqual([
      ["Net Cash from Operating Activities", 0, 2045],
      ["Capital expenditures", 2045, 1880],
      ["Levered free cash flow", 0, 1880],
      ["Dividends and dividend equivalent payments", 1880, -158],
      ["DCF after cash dividends and equivalents", 0, -158],
      // Acquisitions hang from the stated level above (−158); the bar's end is a drawing position.
      ["Acquisition of businesses, net of cash acquired", -158, -2505],
    ]);
    // Only the repurchase line is a stated gap; nothing is unplaced.
    expect(parts(tile, "reason")).toEqual(["— (FY2023 and FY2024)"]);
    expect(parts(tile, "unplaced")).toEqual([]);
    expectNoPlug(tile);
  });

  // Rewritten to the ruling of 2026-11-25 (was "…drawn, latest first…": FY2024, FY2023, FY2022):
  // the ladders follow the one period order, oldest fiscal year first.
  it("three periods: leading paired FY23–FY24 opens by default and FY22 sits in period tabs", () => {
    const { tile } = draw(threePeriodCp1());
    expect(tile.textContent).not.toContain("table view");
    expect(tile.textContent).toContain("Cash conversion · $m, FY22, FY23, FY24");
    const periodTabs = () =>
      within(
        tile.querySelector('[role="group"][aria-label="Cash conversion periods"]') as HTMLElement,
      ).getAllByRole("button");
    expect(periodTabs().map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([
      ["FY23 · FY24", "true"],
      ["FY22", "false"],
    ]);
    // Leading paired FY24 bars with FY23 beneath are open by default, only one waterfall mounted.
    expect(tile.querySelectorAll("[data-ladder], [data-ladder-gap]")).toHaveLength(1);
    const first = (period: string) =>
      tile.querySelector(`[data-ladder="${period}"] rect[data-bar]`) ?? undefined;
    expect(num(first("FY2024"), "data-to")).toBe(4173);
    expect(parts(tile, "prior-value")[0]).toBe("3,395");
    expect(tile.querySelectorAll("[data-prior]").length).toBeGreaterThan(0);

    // Clicking the 3rd period tab (FY22) renders FY2022's standalone waterfall and gaps.
    fireEvent.click(periodTabs()[1] as HTMLElement);
    expect(periodTabs().map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([
      ["FY23 · FY24", "false"],
      ["FY22", "true"],
    ]);
    expect(tile.querySelector("[data-ladder-gap=FY2022]")).toBeNull(); // G-29, C-S7-9
    expect(num(first("FY2022"), "data-to")).toBe(2646); // G-29, C-S7-9
    const reasons = [...tile.querySelectorAll('[data-ladder="FY2022"] [data-part="reason"]')].map(
      (node) => node.textContent,
    );
    expect(reasons.length).toBeGreaterThan(0); // C-S3-1
    for (const reason of reasons) expect(reason).toContain("outside the comparison scope"); // C-S3-1
    expect(first("FY2022")?.getAttribute("data-label")).toBe("EBITDA (Reported)");
    expect(
      tile.querySelector('[data-ladder="FY2022"] svg[role=img]')?.getAttribute("aria-label"),
    ).toContain("EBITDA (Reported) 2,646");

    const rows = openTable(tile);
    expect(rows[0]).toEqual(["Step", "FY22", "FY23", "FY24", "Kind"]);
    // C-D3-3: one fixed first row, "EBITDA", each figure carrying its own basis word; no dash.
    expect(rows[1]).toEqual([
      "EBITDA",
      "2,646 Reported",
      "3,395 Adjusted",
      "4,173 Adjusted",
      "Level",
    ]);
    expect(rows.filter(([step]) => step?.startsWith("EBITDA"))).toHaveLength(1); // C-D3-3
    expect(rows[1]?.some((cell) => cell.includes("–"))).toBe(false); // C-D3-3
  });

  it("an LTM and a forecast column: leading paired fiscal years open, LTM and forecast in tabs", () => {
    // The cash flow statement's FY2024 column is renamed FY2025E and its FY2023 column
    // LTM Jun-2025; EBITDA (Adjusted) still comes from the income statement's FY2023 and FY2024.
    const renamed = edited(cp1Entry(), (table, heading) =>
      heading === "T4.5 Cash flow statement"
        ? {
            ...table,
            headers: table.headers.map((header) =>
              header === "FY2024" ? "FY2025E" : header === "FY2023" ? "LTM Jun-2025" : header,
            ),
          }
        : table,
    );
    const { tile } = draw(renamed);
    expect(tile.textContent).toContain("Cash conversion · $m, FY23, FY24, LTM Jun-25, FY25E");
    const tabs = () =>
      within(
        tile.querySelector('[role="group"][aria-label="Cash conversion periods"]') as HTMLElement,
      ).getAllByRole("button");
    expect(tabs().map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([
      ["FY23 · FY24", "true"],
      ["LTM Jun-25", "false"],
      ["FY25E", "false"],
    ]);
    expect(tile.querySelectorAll("[data-ladder]")).toHaveLength(1);
    expect(tile.querySelector("[data-ladder='FY2024']")).not.toBeNull();
    expect(tile.querySelectorAll("[data-prior]").length).toBeGreaterThan(0);
    fireEvent.click(tabs()[1] as HTMLElement);
    expect(tile.querySelector("[data-ladder='LTM Jun-2025']")).not.toBeNull();
    fireEvent.click(tabs()[2] as HTMLElement);
    expect(tile.querySelector("[data-ladder='FY2025E']")).not.toBeNull();
    const rows = openTable(tile);
    expect(rows[0]).toEqual(["Step", "FY23", "FY24", "LTM Jun-25", "FY25E", "Kind"]);
    expect(rows.find(([step]) => step === "Net Cash from Operating Activities")).toEqual([
      "Net Cash from Operating Activities",
      "Not stated",
      "Not stated",
      "1,375",
      "2,045",
      "Level",
    ]);
  });

  it("a stated tax gap in FY2024 is drawn in place; the steps after it are written, not placed", () => {
    const entry = setLabelled(
      cp1Entry(),
      CASH,
      "Cash taxes paid",
      "FY2024",
      "Not supplied: refund netting unclear",
    );
    const { tile, all } = draw(entry);
    expect(tile.querySelector('[data-gap="Not supplied: refund netting unclear"]')).not.toBeNull();
    expect(spans(all("rect[data-bar]")).slice(0, 3)).toEqual([
      ["EBITDA (Adjusted)", 0, 4173],
      ["Cash Interest Paid", 4173, 3015],
      ["Net Cash from Operating Activities", 0, 2045],
    ]);
    // FY2023's 260 is still drawn beneath the gap slot, from FY2023's own walk.
    const taxes = tile.querySelector('[data-prior="Cash taxes paid"]');
    expect([num(taxes ?? undefined, "data-from"), num(taxes ?? undefined, "data-to")]).toEqual([
      2235, 1975,
    ]);
  });

  it("an FY2023 gap is written beneath with its period and reason", () => {
    const entry = setLabelled(
      cp1Entry(),
      CASH,
      "Capital expenditures",
      "FY2023",
      "Not supplied: restated",
    );
    const { tile } = draw(entry);
    expect(parts(tile, "prior-reason")).toEqual(["FY2023: Not supplied: restated"]);
    // The next earlier level is stated, so the FY2023 walk picks up again there.
    expect(parts(tile, "prior-unplaced")).toEqual([]);
    const fcf = tile.querySelector('[data-prior="Levered free cash flow"]');
    expect(num(fcf ?? undefined, "data-to")).toBe(1236);
  });

  it("words where a number is expected are a gap with the words, never zero", () => {
    const entry = setLabelled(cp1Entry(), CASH, "Capital expenditures", "FY2024", "about 165");
    const { tile } = draw(entry);
    expect(tile.querySelector('[data-gap="about 165"]')).not.toBeNull();
    expect(tile.querySelector('[data-step="Capital expenditures"]')).toBeNull();
  });

  it("a stated zero stays a figure, and a paid amount of zero is not written −0", () => {
    const entry = setLabelled(cp1Entry(), CASH, "Cash taxes paid", "FY2024", "0");
    const { tile } = draw(entry);
    expect(tile.querySelector('[data-step="Cash taxes paid"]')).not.toBeNull();
    expect(parts(tile, "value")[2]).toBe("0");
    expect(tile.textContent).not.toContain("−0");
  });

  it("a negative amount paid (a net refund) is drawn as the rise it is, its figure as written", () => {
    const entry = setLabelled(cp1Entry(), CASH, "Cash taxes paid", "FY2024", "-20");
    const { tile } = draw(entry);
    const taxes = tile.querySelector('[data-step="Cash taxes paid"]') ?? undefined;
    // Hand: 3,015 + 20 = 3,035.
    expect([num(taxes, "data-from"), num(taxes, "data-to")]).toEqual([3015, 3035]);
    expect(parts(tile, "value")[2]).toBe("−20");
    expect(openTable(tile)[3]).toEqual(["Cash taxes paid", "260", "−20", "Deduction, as paid"]);
  });

  it("a step the handoff does not state is a gap row with the reason, not dropped", () => {
    const entry = setLabelled(cp1Entry(), CASH, "Capital expenditures", "Unit", "EUR millions");
    const { tile } = draw(entry);
    // The reason wraps over lines of the drawing, so compare it without the wrapped spaces.
    const reasons = parts(tile, "reason").map((text) => text.replaceAll(" ", ""));
    expect(reasons).toContain(
      "This page could not read capital expenditures because it is in another unit than the other rows.".replaceAll(
        " ",
        "",
      ),
    );
    expect(labels(tile)).toContain("Capital expenditures");
  });

  it("without a cash flow statement: the one gap tile with the true reason", () => {
    render(<CashLadderTile lead={leadProps(dropTable(cp1Entry(), CASH))} />);
    const tile = screen.getByRole("region", { name: "Cash conversion" });
    expect(tile.textContent).toBe(
      "Cash conversionThis page could not read the cash flow statement.",
    );
    expect(tile.querySelector("svg")).toBeNull();
  });
});

describe("cash ladder: nothing stated (round 4b)", () => {
  /** Every numeric cell of every table of the accepted handoff written as a stated gap. */
  const allGap = () =>
    edited(cp1Entry(), (table) => ({
      ...table,
      rows: table.rows.map((row) => ({
        ...row,
        cells: row.cells.map((cell, at) =>
          at >= 1 && /^-?[\d.,]+$/.test(cell) ? "Not supplied: synthetic" : cell,
        ),
      })),
    }));
  it("draws no axis, no plot and no break sentence: the gaps as lines, the table view kept", () => {
    const { tile } = draw(allGap());
    expect(tile.querySelector("svg[role=img]")).toBeNull();
    expect(tile.textContent).not.toMatch(/1\.0|0\.2/);
    expect(tile.querySelectorAll('[data-part="tick"]')).toHaveLength(0);
    expect(tile.textContent).not.toContain("Levels as stated");
    // One chip for the one reason, every label in handoff order beside it.
    const chips = [...tile.querySelectorAll("[data-gap-line]")];
    // Two reasons, so two chips: the synthetic one for every row, and the repurchases' own dash.
    expect(
      [...tile.querySelectorAll("[data-gap-lines] [data-gap]")].map((c) =>
        c.getAttribute("data-gap"),
      ),
    ).toEqual(["Not supplied: synthetic (FY2023 and FY2024)", "— (FY2023 and FY2024)"]);
    const all = chips.map((chip) => chip.getAttribute("data-gap-line")).join("; ");
    for (const label of [
      "Cash Interest Paid",
      "Cash taxes paid",
      "Net Cash from Operating Activities",
      "Capital expenditures",
      "Levered free cash flow",
    ])
      expect(all).toContain(label);
    expect(openTable(tile)[0]).toEqual(["Step", "FY23", "FY24", "Kind"]);
  });
  it("lists a stated figure that cannot be placed once per period, and the gaps merged by reason", () => {
    // The proof shape: EBITDA a gap, Cash Interest Paid 125 in both periods, everything else a gap.
    const entry = edited(allGap(), (table, heading) =>
      heading === "T4.5 Cash flow statement"
        ? {
            ...table,
            rows: table.rows.map((row) =>
              row.cells[0] === "Cash Interest Paid"
                ? {
                    ...row,
                    cells: row.cells.map((cell, at) => (at === 1 || at === 2 ? "125" : cell)),
                  }
                : row,
            ),
          }
        : table,
    );
    const { tile } = draw(entry);
    expect(tile.querySelector("svg[role=img]")).toBeNull();
    expect(tile.textContent).not.toMatch(/1\.0|0\.2|not placed:/);
    expect([...tile.querySelectorAll("[data-unplaced]")].map((item) => item.textContent)).toEqual([
      "Cash Interest Paid 125, FY24: not placed, an earlier step is not stated",
      "Cash Interest Paid 125, FY23: not placed, an earlier step is not stated",
    ]);
    expect(
      [...tile.querySelectorAll("[data-gap-lines] [data-gap]")].map((c) =>
        c.getAttribute("data-gap"),
      ),
    ).toEqual(["Not supplied: synthetic (FY2023 and FY2024)", "— (FY2023 and FY2024)"]);
    const merged = tile.querySelector("[data-gap-line]")?.getAttribute("data-gap-line") ?? "";
    expect(merged).toContain("Net Cash from Operating Activities");
    expect(merged).toContain("Cash taxes paid");
    expect(merged).not.toContain("Cash Interest Paid");
  });
  it("keeps the Waterfall for one placed level and the steps after it", () => {
    const entry = edited(allGap(), (table, heading) =>
      heading === "T4.5 Cash flow statement"
        ? {
            ...table,
            rows: table.rows.map((row) =>
              row.cells[0] === "Net Cash from Operating Activities"
                ? {
                    ...row,
                    cells: row.cells.map((cell, at) => (at === 1 || at === 2 ? "2000" : cell)),
                  }
                : row,
            ),
          }
        : table,
    );
    const { tile } = draw(entry);
    expect(tile.querySelector("svg[role=img]")).not.toBeNull();
    expect(tile.querySelector("[data-unplaced]")).toBeNull();
  });
});

describe("cash ladder: the first level names its basis (C-S3-1, C-D3-3)", () => {
  const northbridge = () =>
    fixtureEntry(
      "CP-1",
      path.resolve(import.meta.dirname, "../../../../../../../proof/handoffs/CP-1.md"),
    );

  it("Northbridge: FY2024 Reported 500 on the bar, FY2023 Adjusted 410 named beneath, one table row", () => {
    const { tile } = draw(northbridge());
    const bar = tile.querySelector('[data-ladder="FY2024"] rect[data-bar]');
    expect(bar?.getAttribute("data-label")).toBe("EBITDA (Reported)"); // C-D3-3
    expect(num(bar ?? undefined, "data-to")).toBe(500);
    const prior = tile.querySelector('[data-ladder="FY2024"] rect[data-prior]');
    expect(num(prior ?? undefined, "data-to")).toBe(410);
    const figure = tile.querySelector("svg[role=img]");
    expect(figure?.getAttribute("aria-label")).toContain(
      "EBITDA (Reported) 500 (FY23 410 Adjusted)",
    ); // C-D3-3
    expect(parts(tile, "prior-value")[0]).toBe("410 Adjusted"); // C-D3-3
    expect(tile.querySelector('[data-label="EBITDA (Adjusted)"]')).toBeNull(); // C-D3-3
    const rows = openTable(tile);
    expect(rows.filter(([step]) => step?.startsWith("EBITDA"))).toEqual([
      ["EBITDA", "410 Adjusted", "500 Reported", "Level"], // C-D3-3
    ]);
  });

  it("an all-Adjusted run reads as before: one EBITDA (Adjusted) row, no tags", () => {
    const { tile } = draw(cp1Entry());
    const rows = openTable(tile);
    expect(rows.filter(([step]) => step?.startsWith("EBITDA"))).toEqual([
      ["EBITDA (Adjusted)", "3,395", "4,173", "Level"],
    ]);
    expect(parts(tile, "prior-value")[0]).toBe("3,395"); // C-D3-3
  });
});

describe("cash ladder: a period with no basis beside one with a basis (C-D3-3)", () => {
  const GAP = "Not supplied: adjusted EBITDA is not stated";
  /** Northbridge with FY2023 Reported 410 and FY2024 only the Adjusted row's stated gap. A mutation. */
  const mutated = () =>
    edited(
      fixtureEntry(
        "CP-1",
        path.resolve(import.meta.dirname, "../../../../../../../proof/handoffs/CP-1.md"),
      ),
      (table, heading) => {
        if (heading === "T4.4 Income statement") {
          const [row] = table.rows;
          if (!row) return table;
          return {
            ...table,
            rows: [
              { ...row, cells: ["EBITDA (Reported)", "410", GAP, "USD millions", "x", "y"] },
              { ...row, cells: ["EBITDA (Adjusted)", GAP, GAP, "USD millions", "x", "y"] },
            ],
          };
        }
        if (heading === "Coverage data")
          return {
            ...table,
            rows: table.rows.map((row) =>
              row.cells[0] === "EBITDA adjusted"
                ? { ...row, cells: row.cells.map((cell, at) => (at === 2 ? GAP : cell)) }
                : row,
            ),
          };
        return table;
      },
    );

  it("one row EBITDA; 410 tagged Reported; the gap keeps its own cell, untagged", () => {
    const { tile } = draw(mutated());
    const rows = openTable(tile).filter(([step]) => step?.startsWith("EBITDA"));
    expect(rows).toEqual([
      ["EBITDA", "410 Reported", expect.stringContaining("Not supplied"), "Level"],
    ]); // C-D3-3
    expect(rows[0]?.[2]).not.toMatch(/Reported|^–$/); // C-D3-3
    // No bar labelled Adjusted holds the 410; its prior line names Reported.
    expect(parts(tile, "prior-value")[0]).toBe("410 Reported"); // C-D3-3
    expect(tile.querySelector("svg[role=img]")?.getAttribute("aria-label")).toContain(
      "410 Reported",
    ); // C-D3-3
    expect(tile.querySelectorAll("[data-ladder]")).toHaveLength(1); // C-D3-3
  });
});

describe("cash ladder: 3+ period tabs and collapsed shared all-gap banners (C-06)", () => {
  it("four periods with two interim 9M columns keep FY23–FY24 paired open and put 9M-25 / 9M-26 into tabs", () => {
    const withInterim = edited(cp1Entry(), (table, heading) => {
      if (heading !== "T4.4 Income statement" && heading !== CASH) return table;
      return {
        ...table,
        headers: [table.headers[0] ?? "Line Item", "9M 2025", "9M 2026", ...table.headers.slice(1)],
        rows: table.rows.map((row) => ({
          ...row,
          cells: [row.cells[0] ?? "", "100", "120", ...row.cells.slice(1)],
        })),
      };
    });
    const { tile } = draw(withInterim);
    const group = tile.querySelector('[role="group"][aria-label="Cash conversion periods"]');
    expect(group).not.toBeNull();
    const tabs = within(group as HTMLElement).getAllByRole("button");
    expect(tabs.map((b) => [b.textContent, b.getAttribute("aria-pressed")])).toEqual([
      ["FY23 · FY24", "true"],
      ["9M-25", "false"],
      ["9M-26", "false"],
    ]);
    expect(tile.querySelectorAll("[data-ladder]")).toHaveLength(1);
    expect(tile.querySelector('[data-ladder="FY2024"] rect[data-prior]')).not.toBeNull();
    fireEvent.click(tabs[2] as HTMLElement);
    expect(tile.querySelector('[data-ladder="9M 2026"]')).not.toBeNull();
  });

  it("collapses repeated identical all-gap periods across 3+ periods into one shared gap banner while keeping distinct reasons separate", () => {
    const withAllGapHistory = edited(cp1Entry(), (table, heading) => {
      if (heading !== "T4.4 Income statement" && heading !== CASH) return table;
      return {
        ...table,
        headers: [
          table.headers[0] ?? "Line Item",
          "FY2020",
          "FY2021",
          "FY2022",
          ...table.headers.slice(1),
        ],
        rows: table.rows.map((row) => ({
          ...row,
          cells: [
            row.cells[0] ?? "",
            "Not supplied: pre-acquisition restated",
            "Not supplied: outside comparison scope",
            "Not supplied: outside comparison scope",
            ...row.cells.slice(1),
          ],
        })),
      };
    });
    const { tile } = draw(withAllGapHistory);
    // Only one drawable paired view (FY23/FY24), so no empty tabs are offered for all-gap periods.
    expect(tile.querySelector('[role="group"][aria-label="Cash conversion periods"]')).toBeNull();
    expect(tile.querySelector('[data-ladder="FY2024"] rect[data-prior]')).not.toBeNull();
    const banners = [...tile.querySelectorAll("[data-ladder-gap]")].map((node) => node.textContent);
    expect(banners).toEqual([
      "FY20: Not supplied: pre-acquisition restated",
      "FY21, FY22: Not supplied: outside comparison scope",
    ]);
  });

  it("preserves distinct gap reasons on paired FY23/FY24 when both are all-gaps alongside a drawable 3rd period", () => {
    const allGapPaired = edited(cp1Entry(), (table, heading) => {
      if (heading !== "T4.4 Income statement" && heading !== CASH) return table;
      const gapFor = (header: string) =>
        header === "FY2023"
          ? "Not supplied: FY23 restated"
          : header === "FY2024"
            ? "Not supplied: FY24 pending audit"
            : null;
      return {
        ...table,
        headers: [...table.headers.slice(0, 3), "9M 2025", ...table.headers.slice(3)],
        rows: table.rows.map((row) => ({
          ...row,
          cells: [
            row.cells[0] ?? "",
            gapFor(table.headers[1] ?? "") ?? row.cells[1] ?? "",
            gapFor(table.headers[2] ?? "") ?? row.cells[2] ?? "",
            "120",
            ...row.cells.slice(3),
          ],
        })),
      };
    });
    const { tile } = draw(allGapPaired);
    expect(tile.querySelector('[role="group"][aria-label="Cash conversion periods"]')).toBeNull();
    expect(tile.querySelector('[data-ladder="9M 2025"]')).not.toBeNull();
    const banners = [...tile.querySelectorAll("[data-ladder-gap]")].map((node) => node.textContent);
    expect(banners).toEqual([
      "FY23: Not supplied: FY23 restated",
      "FY24: Not supplied: FY24 pending audit",
    ]);
  });

  it("collapses identical gap reasons across paired FY23/FY24 and a 3rd all-gap period alongside a drawable 4th period", () => {
    const allGapThreeWithFourth = edited(cp1Entry(), (table, heading) => {
      if (heading !== "T4.4 Income statement" && heading !== CASH) return table;
      return {
        ...table,
        headers: [
          table.headers[0] ?? "Line Item",
          "FY2022",
          ...table.headers.slice(1, 3),
          "9M 2025",
          ...table.headers.slice(3),
        ],
        rows: table.rows.map((row) => ({
          ...row,
          cells: [
            row.cells[0] ?? "",
            "Not supplied: outside comparison scope",
            "Not supplied: outside comparison scope",
            "Not supplied: outside comparison scope",
            "120",
            ...row.cells.slice(3),
          ],
        })),
      };
    });
    const { tile } = draw(allGapThreeWithFourth);
    expect(tile.querySelector('[role="group"][aria-label="Cash conversion periods"]')).toBeNull();
    expect(tile.querySelector('[data-ladder="9M 2025"]')).not.toBeNull();
    const banners = [...tile.querySelectorAll("[data-ladder-gap]")].map((node) => node.textContent);
    expect(banners).toEqual(["FY22, FY23, FY24: Not supplied: outside comparison scope"]);
  });
});
