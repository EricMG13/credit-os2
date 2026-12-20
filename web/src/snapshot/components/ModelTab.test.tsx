// The Model tab, drawn inside the Snapshot. The figures are a small hand-worked run: the Base case
// grows revenue 10% a year on a 20% margin, the Downside case is flat. Expected figures are worked
// by hand from the forward model's year rule, never read back from the engine.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as exportCsv from "../engines/exportModelCsv";
import { DEFAULT_CASE_ASSUMPTIONS, setAllDriverDelta } from "../engines/modelEngine";
import { MAX_CHECKPOINTS } from "../engines/modelHistory";
import * as save from "../engines/saveFinalizedHtml";
import { SnapshotApp } from "../SnapshotApp";
import type {
  AnalystState,
  ForecastYearBaseline,
  ModelCell,
  ModelPeriod,
  ModelRow,
  SnapshotPayload,
} from "../types";
import { AssumptionsScrubberRail } from "./AssumptionsScrubberRail";
import { ModelHistoryControls } from "./ModelHistoryControls";
import { ScrubberCell } from "./ScrubberField";
import { makePayload } from "./payload.fixture";

type Model = SnapshotPayload["model"];

const period = (id: string, group: ModelPeriod["group"], compact = id): ModelPeriod => ({
  id,
  label: id,
  compactLabel: compact,
  group,
  endDate: null,
  yearIndex: null,
});

const PERIODS: readonly ModelPeriod[] = [
  ...["Q1", "Q2", "Q3", "Q4", "Q5"].map((id) => period(id, "quarterly")),
  period("FY25", "historic"),
  period("LTM", "ltm"),
  ...["B1", "B2", "B3"].map((id, i) => period(id, "base", `Y${String(i + 1)}`)),
  ...["D1", "D2", "D3"].map((id, i) => period(id, "downside", `Y${String(i + 1)}`)),
];

interface Series {
  base: readonly number[];
  down: readonly number[];
}

const figures = (base: readonly number[], down: readonly number[]): Series => ({ base, down });

const REVENUE = figures([1100, 1210, 1331], [1000, 1000, 1000]);
const EBITDA = figures([220, 242, 266.2], [180, 180, 180]);
const INTEREST = figures([60, 60, 60], [60, 60, 60]);
const TAX = figures([55, 60.5, 66.55], [50, 50, 50]);
const CFO = figures([105, 121.5, 139.65], [70, 70, 70]);
const CAPEX = figures([44, 48.4, 53.24], [40, 40, 40]);
const FCF = figures([61, 73.1, 86.41], [30, 30, 30]);

const money = (value: number): string =>
  value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function cellsFor(series: Series | null, format: (value: number) => string): ModelRow["cells"] {
  return Object.fromEntries(
    PERIODS.map((p): [string, ModelCell] => {
      const index = Number(p.id.slice(1)) - 1;
      const value =
        series === null ? undefined : (p.group === "base" ? series.base : series.down)[index];
      const forecast = p.group === "base" || p.group === "downside";
      return value === undefined || !forecast
        ? [p.id, { value: null, display: "–", traceId: null, reason: "not in handoff" }]
        : [
            p.id,
            { value: String(value), display: format(value), traceId: "t.profile", reason: null },
          ];
    }),
  );
}

function row(
  id: string,
  label: string,
  series: Series | null,
  extra: Partial<ModelRow> = {},
  format: (value: number) => string = money,
): ModelRow {
  return {
    id,
    label,
    display: label,
    style: "plain",
    groupParentId: null,
    editable: true,
    formatKind: "money",
    unit: null,
    cells: cellsFor(series, format),
    ...extra,
  };
}

function year(id: string, i: number, base: boolean, noCapex: boolean): ForecastYearBaseline {
  const pick = (series: Series) => String((base ? series.base : series.down)[i]);
  return {
    period_id: id,
    revenue: pick(REVENUE),
    ebitda: pick(EBITDA),
    interest: pick(INTEREST),
    tax_wc: pick(TAX),
    cfo: pick(CFO),
    capex: noCapex ? null : pick(CAPEX),
    fcf: pick(FCF),
    closing_debt: "1000",
    closing_cash: "100",
    undrawn: "100",
    liquidity: "200",
    net_debt: "900",
    drivers: {},
  };
}

function buildModel(noDownsideCapex = false): Model {
  const section = (title: string, rows: ModelRow[]) => ({ id: title, title, rows });
  const percent = (value: number) => `${(value * 100).toFixed(1)}%`;
  return {
    unit: "USD millions",
    periods: PERIODS,
    sections: [
      section("Income statement", [
        row("r-rev", "Revenue", REVENUE),
        row(
          "r-yoy",
          "Revenue YoY",
          figures([0.1, 0.1, 0.1], [0, 0, 0]),
          { editable: false, formatKind: "percent", groupParentId: "r-rev" },
          percent,
        ),
        row("r-ebitda", "Adj. EBITDA", EBITDA),
      ]),
      section("Cash flow", [
        row("r-int", "Cash interest", INTEREST),
        row("r-tax", "Cash taxes and working capital, combined", TAX),
        row("r-cfo", "CFO", CFO),
        row("r-capex", "Capex and intangibles", CAPEX),
        row("r-fcf", "FCF", FCF),
      ]),
      section("Balance sheet", [
        row("r-debt", "Total debt", figures([1000, 1000, 1000], [1000, 1000, 1000])),
      ]),
      section("As reported", [row("r-rep", "Reported revenue", REVENUE, { editable: false })]),
    ],
    forecastEngine: {
      ebitda_basis: "adj_ebitda",
      downside_mode: "drivers",
      outflow_signs: {},
      anchor_period_id: null,
      anchor_revenue: null,
      anchor_closing_debt: null,
      anchor_closing_cash: null,
      anchor_undrawn: null,
      base_years: ["B1", "B2", "B3"].map((id, i) => year(id, i, true, false)),
      downside_years: ["D1", "D2", "D3"].map((id, i) => year(id, i, false, noDownsideCapex)),
    },
  };
}

function draw(noDownsideCapex = false, tweak: (model: Model) => void = () => undefined) {
  const payload = makePayload();
  payload.model = buildModel(noDownsideCapex);
  tweak(payload.model);
  payload.kpis = {
    ...payload.kpis,
    ltmAdjEbitda: {
      ...payload.kpis.ltmAdjEbitda,
      value: "220",
      display: "220.0",
      modelRef: {
        section: "Income statement",
        rowId: "r-ebitda",
        primaryPeriodId: "B1",
        comparePeriodIds: [],
        formatKind: "money",
      },
    },
  };
  return render(
    <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />,
  );
}

const queryCell = (rowId: string, periodId: string) =>
  document.querySelector<HTMLElement>(`[data-cell="${rowId}:${periodId}"]`);

function cellAt(rowId: string, periodId: string): HTMLElement {
  const found = queryCell(rowId, periodId);
  if (found === null) throw new Error(`No cell ${rowId}:${periodId} is drawn`);
  return found;
}

const press = (el: HTMLElement, key: string, shiftKey = false) =>
  fireEvent.keyDown(el, { key, shiftKey });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const field = (name: string) => screen.getByRole("spinbutton", { name });

// Select a cell, open its editor with Enter, type, and commit with Enter.
function enter(rowId: string, periodId: string, text: string) {
  fireEvent.click(cellAt(rowId, periodId));
  press(cellAt(rowId, periodId), "Enter");
  const box = screen.getByRole("textbox", { name: /^Edit / });
  fireEvent.change(box, { target: { value: text } });
  press(box, "Enter");
}

function drag(name: string, from: number, to: number) {
  fireEvent.pointerDown(field(name), { clientX: from, button: 0, pointerId: 1 });
  fireEvent.pointerMove(field(name), { clientX: to, pointerId: 1 });
}

beforeEach(() => {
  window.location.hash = "#model";
  // jsdom does not implement pointer capture.
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
});

afterEach(() => {
  window.location.hash = "";
});

describe("formula bar and navigation", () => {
  it("shows the coordinate, the working and a trace control, and follows the keys", () => {
    draw();
    expect(screen.getByText("Select a cell to see how it is worked.")).toBeInTheDocument();
    fireEvent.click(cellAt("r-rev", "B1"));
    expect(screen.getByText("I3")).toBeInTheDocument();
    expect(screen.getByText("Baseline run figure")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Trace Revenue/ })).toBeInTheDocument();
    press(cellAt("r-rev", "B1"), "ArrowRight");
    expect(screen.getByText("J3")).toBeInTheDocument();
    press(cellAt("r-rev", "B2"), "ArrowDown");
    expect(screen.getByText("J4")).toBeInTheDocument();
    press(cellAt("r-yoy", "B2"), "Tab");
    expect(screen.getByText("K4")).toBeInTheDocument();
    press(cellAt("r-yoy", "B3"), "Tab", true);
    expect(screen.getByText("J4")).toBeInTheDocument();
  });
});

describe("overrides", () => {
  it("overrides a cell inline, moves what follows, and resets it", () => {
    draw();
    enter("r-rev", "B1", "1400");
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,400.0");
    expect(screen.getByText("Manual override")).toBeInTheDocument();
    // EBITDA is a share of revenue: 220 + (1400 − 1100) × 220 / 1100.
    expect(cellAt("r-ebitda", "B1")).toHaveTextContent("280.0");
    click("Reset cell");
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,100.0");
    expect(screen.queryByText("Manual override")).not.toBeInTheDocument();
  });

  it("clears an override with Delete", () => {
    draw();
    enter("r-rev", "B1", "1400");
    press(cellAt("r-rev", "B1"), "Delete");
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,100.0");
  });

  it("makes no override when an editor is left unchanged", () => {
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    press(cellAt("r-rev", "B1"), "Enter");
    fireEvent.blur(screen.getByRole("textbox", { name: "Edit Revenue" }));
    expect(screen.queryByRole("textbox", { name: "Edit Revenue" })).not.toBeInTheDocument();
    expect(cellAt("r-rev", "B1")).not.toHaveAttribute("data-overridden");
    expect(screen.queryByText("Manual override")).not.toBeInTheDocument();
  });

  it("does not open a read-only row", () => {
    draw();
    fireEvent.click(cellAt("r-yoy", "B1"));
    press(cellAt("r-yoy", "B1"), "Enter");
    expect(screen.queryByRole("textbox", { name: /^Edit / })).not.toBeInTheDocument();
  });

  it("pastes a block, skipping the read-only row", () => {
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    fireEvent.paste(cellAt("r-rev", "B1"), {
      clipboardData: { getData: () => "1400\t1500\n320\t350" },
    });
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,400.0");
    expect(cellAt("r-rev", "B2")).toHaveTextContent("1,500.0");
    expect(cellAt("r-yoy", "B1")).not.toHaveAttribute("data-overridden");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Pasted 2 values; skipped 2 read-only cells",
    );
  });

  it("C-L2: reports read-only and unreadable paste skips separately", () => {
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    fireEvent.paste(cellAt("r-rev", "B1"), {
      clipboardData: { getData: () => "1400\tnot-a-number\n320\t350" },
    });
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,400.0");
    expect(screen.getByRole("status")).toHaveTextContent(
      "Pasted 1 value; skipped 2 read-only cells, 1 unreadable value",
    );
    fireEvent.paste(cellAt("r-rev", "B1"), {
      clipboardData: { getData: () => "1400\t1500\n320\tbad" },
    });
    // Row 2 is r-yoy (read-only), so "bad" on read-only counts as read-only skip, while editable bad token counts as unreadable:
    fireEvent.paste(cellAt("r-rev", "B1"), {
      clipboardData: { getData: () => "bad\t1500\n320\t350" },
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Pasted 1 value; skipped 2 read-only cells, 1 unreadable value",
    );
    fireEvent.paste(cellAt("r-ebitda", "B1"), {
      clipboardData: { getData: () => "1400\tbad\t1500" },
    });
    expect(screen.getByRole("status")).toHaveTextContent(
      "Pasted 2 values; skipped 1 unreadable value",
    );
  });
});

describe("cursor-drag scrubbers", () => {
  it("drags the Base case, lights the cells it moves and leaves Downside alone", () => {
    draw();
    drag("Revenue growth — all years", 100, 120);
    // 20px is five steps of 0.5 points; year one is 1,100 × 1.025.
    expect(field("Revenue growth — all years")).toHaveValue(2.5);
    expect(field("Revenue growth — Y1")).toHaveValue(2.5);
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,127.5");
    expect(cellAt("r-rev", "D1")).toHaveTextContent("1,000.0");
    expect(cellAt("r-rev", "B1")).toHaveAttribute("data-highlighted", "true");
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    expect(cellAt("r-rev", "B1")).not.toHaveAttribute("data-highlighted");
  });

  it("treats a small move as a click that focuses the box", () => {
    draw();
    drag("Revenue growth — all years", 100, 101);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    expect(field("Revenue growth — all years")).toHaveValue(0);
    expect(field("Revenue growth — all years")).toHaveFocus();
  });

  it("resets on double-click and on the discoverable clear pill", () => {
    draw();
    drag("Revenue growth — all years", 100, 120);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    const clearAllPill = screen.getByRole("button", { name: "Clear all — Revenue growth" });
    expect(clearAllPill).toHaveClass("min-h-8", "min-w-8");
    expect(clearAllPill.getAttribute("aria-label")?.startsWith("Clear all")).toBe(true);
    fireEvent.click(clearAllPill);
    expect(field("Revenue growth — all years")).toHaveValue(0);
    expect(field("Revenue growth — Y1")).toHaveValue(0);
    drag("Revenue growth — all years", 100, 120);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    fireEvent.doubleClick(field("Revenue growth — all years"));
    expect(field("Revenue growth — all years")).toHaveValue(0);
  });

  it("edits each case and each year side-by-side", () => {
    draw();
    drag("Revenue growth — all years", 100, 120);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    expect(field("Revenue growth — all years")).toHaveClass("border-action", "text-action");
    click("Downside");
    expect(field("Revenue growth — all years")).toHaveValue(0);
    drag("Revenue growth — all years", 100, 108);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    expect(field("Revenue growth — all years")).toHaveValue(1);
    expect(field("Revenue growth — all years")).toHaveClass(
      "border-warning-edge",
      "text-pastel-amber-ink",
    );
    click("Base");
    expect(field("Revenue growth — all years")).toHaveValue(2.5);
    fireEvent.change(field("Revenue growth — Y1"), { target: { value: "3" } });
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,133.0");
    // Year two kept the 2.5 the All column broadcast, while Year one is pinned to 3.
    expect(field("Revenue growth — Y2")).toHaveValue(2.5);
    expect(field("Revenue growth — Y1")).toHaveValue(3);
    expect(screen.getByRole("button", { name: "Clear Y1 — Revenue growth" })).toHaveClass(
      "min-h-8",
      "min-w-8",
    );
    fireEvent.doubleClick(field("Revenue growth — Y1"));
    expect(field("Revenue growth — Y1")).toHaveValue(2.5);
  });

  it("disables a driver whose baseline account the run does not supply", () => {
    draw(true);
    expect(field("Capex % revenue — all years")).toBeEnabled();
    click("Downside");
    expect(field("Capex % revenue — all years")).toBeDisabled();
    expect(screen.getAllByTitle("Not supplied in this run's forecast").length).toBeGreaterThan(0);
  });

  it("G-M1: guards releasePointerCapture on uncaptured pointerUp and pointerCancel and fires onDragStart/onDragEnd", () => {
    draw();
    const box = field("Revenue growth — all years");
    const captured = new Set<number>();
    const release = vi.fn((id: number) => {
      if (!captured.has(id)) throw new DOMException("No active pointer", "NotFoundError");
      captured.delete(id);
    });
    box.setPointerCapture = vi.fn((id: number) => {
      captured.add(id);
    });
    box.hasPointerCapture = vi.fn((id: number) => captured.has(id));
    box.releasePointerCapture = release;

    const errors: unknown[] = [];
    const onError = (event: ErrorEvent) => {
      errors.push(event.error ?? event.message);
      event.preventDefault();
    };
    window.addEventListener("error", onError);
    try {
      // Uncaptured pointerUp (no prior pointerDown) and right-click pointerDown + pointerCancel
      fireEvent.pointerUp(box, { pointerId: 7 });
      fireEvent.pointerDown(box, { clientX: 100, button: 2, pointerId: 8 });
      fireEvent.pointerCancel(box, { pointerId: 8 });
      // Captured pointerDown whose capture was already lost before pointerCancel
      fireEvent.pointerDown(box, { clientX: 100, button: 0, pointerId: 9 });
      captured.delete(9);
      fireEvent.pointerCancel(box, { pointerId: 9 });
      // Normal captured pointerDown + pointerUp releases cleanly
      fireEvent.pointerDown(box, { clientX: 100, button: 0, pointerId: 10 });
      fireEvent.pointerUp(box, { pointerId: 10 });
    } finally {
      window.removeEventListener("error", onError);
    }
    expect(errors).toEqual([]);
    expect(release).toHaveBeenCalledTimes(1);
    expect(release).toHaveBeenCalledWith(10);

    // Direct ScrubberCell drag callback contract: pointerUp and pointerCancel both fire onDragEnd when moved.
    const onDragStart = vi.fn();
    const onDragEnd = vi.fn();
    const onChange = vi.fn();
    const onActive = vi.fn();
    render(
      <ScrubberCell
        ariaLabel="Unit drag test"
        value={0}
        caseId="base"
        step={0.5}
        min={-25}
        max={25}
        onChange={onChange}
        onActive={onActive}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
      />,
    );
    const unitInput = screen.getByRole("spinbutton", { name: "Unit drag test" });
    fireEvent.pointerDown(unitInput, { clientX: 50, button: 0, pointerId: 2 });
    fireEvent.pointerMove(unitInput, { clientX: 62, pointerId: 2 });
    expect(onDragStart).toHaveBeenCalledTimes(1);
    fireEvent.pointerCancel(unitInput, { pointerId: 2 });
    expect(onDragEnd).toHaveBeenCalledTimes(1);
  });
});

describe("toolbar and folding", () => {
  it("shows quarters on request", () => {
    draw();
    expect(queryCell("r-rev", "Q1")).toBeNull();
    click("Show quarters");
    expect(cellAt("r-rev", "Q1")).toBeInTheDocument();
  });

  it("filters the forecast by scenario", () => {
    draw();
    click("Base only");
    expect(queryCell("r-rev", "B1")).not.toBeNull();
    expect(queryCell("r-rev", "D1")).toBeNull();
    click("Downside only");
    expect(queryCell("r-rev", "B1")).toBeNull();
    expect(queryCell("r-rev", "D1")).not.toBeNull();
    click("Base + Downside");
    expect(queryCell("r-rev", "B1")).not.toBeNull();
    expect(queryCell("r-rev", "D1")).not.toBeNull();
  });

  it("folds a parent row and opens the As reported section", () => {
    draw();
    click("Collapse Revenue");
    expect(queryCell("r-yoy", "B1")).toBeNull();
    click("Expand Revenue");
    expect(queryCell("r-yoy", "B1")).not.toBeNull();
    expect(queryCell("r-rep", "B1")).toBeNull();
    click("As reported");
    expect(queryCell("r-rep", "B1")).not.toBeNull();
  });

  it("resets every override at once via two-step armed Reset all", () => {
    draw();
    enter("r-rev", "B1", "1400");
    click(/Reset all/);
    const confirmBtn = screen.getByRole("button", { name: "Confirm reset?" });
    expect(confirmBtn).toHaveClass("border-error-edge", "bg-error-fill", "text-error-text");
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,400.0");
    fireEvent.click(confirmBtn);
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,100.0");
    expect(screen.queryByRole("button", { name: /Reset all/ })).not.toBeInTheDocument();
  });
});

describe("the rest of the Snapshot follows the Model", () => {
  it("updates the key figures and the edited count", async () => {
    draw();
    enter("r-rev", "B1", "1400");
    window.location.hash = "#snapshot";
    await screen.findByRole("region", { name: "Key figures" });
    expect(screen.getByTestId("kpi-ltmAdjEbitda")).toHaveTextContent("280.0");
    expect(screen.getByRole("link", { name: /Model and forecast/ })).toHaveTextContent("1 edited");
  });

  it("C-M1: badges scrubbed Model cells, affected KPI tile, and LeverageChart in Edit and Reader modes", async () => {
    draw(false, (model) => {
      model.sections = [
        ...model.sections,
        {
          id: "cm",
          title: "Credit metrics",
          rows: [
            row(
              "r-nl",
              "Net leverage",
              figures([4.1, 3.8, 3.5], [4.9, 4.9, 4.9]),
              { editable: false, formatKind: "multiple" },
              (v) => `${v.toFixed(2)}x`,
            ),
          ],
        },
      ];
    });
    drag("Revenue growth — all years", 100, 120);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });

    const revCell = cellAt("r-rev", "B1");
    expect(revCell).toHaveAttribute("data-scrubbed", "true");
    expect(revCell).not.toHaveAttribute("data-overridden");
    expect(revCell).toHaveClass("text-pastel-amber-ink");

    window.location.hash = "#snapshot";
    const kpiSection = await screen.findByRole("region", { name: "Key figures" });
    const ebitdaTile = screen.getByTestId("kpi-ltmAdjEbitda").closest("div");
    expect(ebitdaTile).not.toBeNull();
    expect(within(ebitdaTile as HTMLElement).getByText("What-if")).toHaveClass(
      "bg-pastel-amber-fill",
      "text-pastel-amber-ink",
    );
    const creditTile = within(kpiSection).getByTestId("kpi-creditScore").closest("div");
    expect(within(creditTile as HTMLElement).queryByText("What-if")).toBeNull();
    const chartPanel = screen.getByRole("region", { name: /Net leverage/ });
    expect(within(chartPanel).getByText("What-if")).toHaveClass(
      "bg-pastel-amber-fill",
      "text-pastel-amber-ink",
    );

    click("Reader");
    expect(
      within(screen.getByTestId("kpi-ltmAdjEbitda").closest("div") as HTMLElement).getByText(
        "What-if",
      ),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: /Net leverage/ })).getByText("What-if"),
    ).toBeInTheDocument();

    window.location.hash = "#model";
    await screen.findByRole("region", { name: "Model and forecast" });
    expect(cellAt("r-rev", "B1")).toHaveAttribute("data-scrubbed", "true");
    expect(cellAt("r-rev", "B1")).toHaveClass("text-pastel-amber-ink");
  });
});

describe("W3 fix round 1", () => {
  it("S-1: a cell hidden by a toggle is no longer selected and the grid stays reachable", () => {
    draw();
    click("Show quarters");
    fireEvent.click(cellAt("r-rev", "Q1"));
    expect(screen.getByText("B3")).toBeInTheDocument();
    click("Show quarters");
    expect(screen.queryByText("B3")).not.toBeInTheDocument();
    expect(screen.getByText("Select a cell to see how it is worked.")).toBeInTheDocument();
    const tabbable = document.querySelectorAll('[data-cell][tabindex="0"]');
    expect(tabbable).toHaveLength(1);
  });

  it("S-1: folding the row that holds the selection clears it", () => {
    draw();
    fireEvent.click(cellAt("r-yoy", "B1"));
    click("Collapse Revenue");
    expect(screen.getByText("Select a cell to see how it is worked.")).toBeInTheDocument();
  });

  it("Q-1: a scrubber box accepts an emptied box and a key-by-key negative", () => {
    draw();
    const box = field("Revenue growth — all years");
    fireEvent.focus(box);
    fireEvent.change(box, { target: { value: "2" } });
    fireEvent.change(box, { target: { value: "" } });
    expect(box).toHaveValue(null);
    fireEvent.change(box, { target: { value: "-" } });
    fireEvent.change(box, { target: { value: "-2.5" } });
    expect(box).toHaveValue(-2.5);
    fireEvent.blur(box);
    expect(box).toHaveValue(-2.5);
  });

  it("Q-2: Enter and Escape on an inline edit return focus to the cell", () => {
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    cellAt("r-rev", "B1").focus();
    press(cellAt("r-rev", "B1"), "Enter");
    const box = screen.getByRole("textbox", { name: "Edit Revenue" });
    fireEvent.change(box, { target: { value: "1400" } });
    press(box, "Enter");
    expect(cellAt("r-rev", "B1")).toHaveFocus();
    press(cellAt("r-rev", "B1"), "ArrowRight");
    expect(cellAt("r-rev", "B2")).toHaveFocus();
    press(cellAt("r-rev", "B2"), "Enter");
    press(screen.getByRole("textbox", { name: "Edit Revenue" }), "Escape");
    expect(cellAt("r-rev", "B2")).toHaveFocus();
  });

  it("Q-3: the scroll region is named, focusable, and isolated below the sticky header; the formula text has a title", () => {
    draw();
    expect(screen.getByRole("banner")).toHaveClass("z-30");
    const region = screen.getByRole("region", { name: "Model grid" });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(region).toHaveClass("relative", "z-0", "isolate");
    fireEvent.click(cellAt("r-rev", "B1"));
    expect(screen.getByText("Baseline run figure")).toHaveAttribute("title", "Baseline run figure");
    click(/Trace Revenue/);
    const traceDialog = screen.getByRole("dialog", { name: "Trace" });
    expect(traceDialog.closest(".z-40")).not.toBeNull();
  });

  it("S-3: As reported rows are hidden from print", () => {
    draw();
    click("As reported");
    expect(cellAt("r-rep", "B1").closest("tr")).toHaveClass("print:hidden");
  });

  it("S-5: the reset badge counts scrubbed drivers too", () => {
    draw();
    drag("Revenue growth — all years", 100, 120);
    fireEvent.pointerUp(field("Revenue growth — all years"), { pointerId: 1 });
    expect(screen.getByRole("button", { name: /Reset all/ })).toHaveTextContent("1");
  });

  it("Q-4: an overridden cell keeps its hairline left border and one text colour", () => {
    draw();
    enter("r-rev", "B1", "1400");
    const td = cellAt("r-rev", "B1");
    expect(td).toHaveClass("border-l", "border-border-hairline");
    expect(td).not.toHaveClass("border-dotted");
    expect(td).not.toHaveClass("text-text-primary");
  });

  it("Q-5: paste into an open editor is left to the editor", () => {
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    press(cellAt("r-rev", "B1"), "Enter");
    const box = screen.getByRole("textbox", { name: "Edit Revenue" });
    fireEvent.paste(box, { clipboardData: { getData: () => "1400\t1500" } });
    expect(cellAt("r-rev", "B2")).not.toHaveAttribute("data-overridden");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("S-4: side-by-side matrix marks a pinned year as changed while leaving All at 0", () => {
    draw();
    fireEvent.change(field("Revenue growth — Y2"), { target: { value: "2" } });
    expect(field("Revenue growth — all years")).toHaveValue(0);
    expect(field("Revenue growth — Y2")).toHaveValue(2);
    expect(screen.getByRole("button", { name: "Clear Y2 — Revenue growth" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reset 1 base change" })).toHaveTextContent(
      "Reset 1",
    );
  });
});

describe("display polish", () => {
  const RAW = "298.12345678901234567";

  it("draws a long money decimal to one place; the formula bar keeps the written value", () => {
    draw(false, (model) => {
      const target = model.sections[0]?.rows[2]?.cells["B1"];
      if (target !== undefined) target.display = RAW;
    });
    expect(cellAt("r-ebitda", "B1")).toHaveTextContent("298.1");
    expect(cellAt("r-ebitda", "B1")).not.toHaveTextContent(RAW);
    fireEvent.click(cellAt("r-ebitda", "B1"));
    expect(screen.getByRole("textbox", { name: "Cell value" })).toHaveValue(RAW);
    press(cellAt("r-ebitda", "B1"), "Enter");
    expect(screen.getByRole("textbox", { name: "Edit Adj. EBITDA" })).toHaveValue(RAW);
  });

  it("opens the as reported supporting tables with values and trace controls", () => {
    draw(false, (model) => {
      model.asReportedTables = [
        {
          title: "Reported debt",
          columns: ["FY24"],
          rows: [
            {
              label: "Senior notes",
              cells: { FY24: { value: "5", display: "5.0", traceId: "t.profile", reason: null } },
            },
          ],
        },
      ];
    });
    const toggle = screen.getByRole("button", { name: /As reported supporting tables/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("Reported debt")).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(screen.getByText("Reported debt")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "FY24" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: /5\.0/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Trace Senior notes FY24/ })).toBeInTheDocument();
  });

  it("SW-3: disables Automatic cash sweep when forecast years are empty and wraps action bar", () => {
    const view = draw(false, (model) => {
      model.forecastEngine.base_years = [];
      model.forecastEngine.downside_years = [];
    });
    expect(screen.getByRole("checkbox", { name: "Automatic cash sweep" })).toBeDisabled();
    expect(screen.getByText("No forecast years in this run.")).toBeInTheDocument();
    expect(field("Revenue growth — all years")).toBeDisabled();
    view.unmount();

    draw();
    const sweep = screen.getByRole("checkbox", { name: "Automatic cash sweep" });
    expect(sweep).toBeEnabled();
    fireEvent.click(sweep);
    expect(screen.getByRole("button", { name: "Copy Base to Downside" }).parentElement).toHaveClass(
      "flex-col",
    );
    expect(screen.getByRole("button", { name: "Copy Base to Downside" })).not.toHaveClass("flex-1");
    expect(screen.getByRole("button", { name: "Reset 1 base change" })).not.toHaveClass("flex-1");
  });

  it("P1: the Reader grid drops row numbers and column letters; sections span all", () => {
    draw();
    const grid = () => screen.getByRole("region", { name: "Model grid" });
    const chrome = () => grid().querySelectorAll("td.w-10, thead span.mr-2");
    const spans = () => {
      const heads = grid().querySelectorAll("thead tr:nth-child(2) th").length;
      const section = grid().querySelector('th[scope="rowgroup"]');
      return [heads, Number(section?.getAttribute("colspan"))] as const;
    };
    expect(chrome().length).toBeGreaterThan(0);
    const [editHeads, editSpan] = spans();
    expect(editSpan).toBe(editHeads - 1);
    click("Reader");
    expect(chrome()).toHaveLength(0);
    const [readerHeads, readerSpan] = spans();
    expect(readerSpan).toBe(readerHeads);
    expect(cellAt("r-rev", "B1").closest("tr")?.firstElementChild?.tagName).toBe("TH");
  });
});

// --- Slice M2: Model Controls UI & Wiring ---------------------------------------------------------

function drawFullScenarioModel(
  opts: {
    noForecast?: boolean;
    noDownside?: boolean;
    basis?: SnapshotPayload["model"]["forecastEngine"]["ebitda_basis"];
    negativeCashAndDebt?: boolean;
    initialAnalyst?: AnalystState;
  } = {},
) {
  const payload = makePayload();
  const baseModel = buildModel(false);
  const basis = opts.basis ?? "adj_ebitda";
  const ltmLabel = basis === "structuring_ebitda" ? "LTM Structuring EBITDA" : "LTM Adj. EBITDA";
  const netLabel =
    basis === "structuring_ebitda" ? "Net leverage on Structuring EBITDA" : "Net leverage";
  const coverLabel =
    basis === "structuring_ebitda" ? "Interest cover on Structuring EBITDA" : "Interest cover";

  const cashSeries = opts.negativeCashAndDebt
    ? figures([-20, -10, 5], [-40, -50, -60])
    : figures([161, 234.1, 320.51], [130, 160, 190]);
  const debtSeries = opts.negativeCashAndDebt
    ? figures([100, 100, 100], [100, 100, 100])
    : figures([1000, 1000, 1000], [1000, 1000, 1000]);
  const netDebtSeries = figures(
    debtSeries.base.map((d, i) => d - (cashSeries.base[i] ?? 0)),
    debtSeries.down.map((d, i) => d - (cashSeries.down[i] ?? 0)),
  );
  const netLevSeries = opts.negativeCashAndDebt
    ? figures([0.55, 0.45, 0.36], [0.78, 0.83, 0.89])
    : figures([3.81, 3.16, 2.55], [4.83, 4.67, 4.5]);
  const coverSeries = figures([3.67, 4.03, 4.44], [3.0, 3.0, 3.0]);

  baseModel.sections = [
    ...baseModel.sections.map((s) => {
      if (s.title === "Income statement" && basis === "structuring_ebitda") {
        return {
          ...s,
          rows: [...s.rows, row("r-struct", "Structuring EBITDA", EBITDA)],
        };
      }
      if (s.title === "Balance sheet") {
        return {
          ...s,
          rows: [
            row("r-cash", "Cash", cashSeries),
            row("r-debt", "Total debt", debtSeries),
            row("r-nd", "Net debt", netDebtSeries),
          ],
        };
      }
      return s;
    }),
    {
      id: "cm",
      title: "Credit metrics",
      rows: [
        row("r-ltm-eb", ltmLabel, EBITDA, { editable: false }),
        row(
          "r-nl",
          netLabel,
          netLevSeries,
          { editable: false, formatKind: "multiple" },
          (v) => `${v.toFixed(2)}x`,
        ),
        row(
          "r-ic",
          coverLabel,
          coverSeries,
          { editable: false, formatKind: "multiple" },
          (v) => `${v.toFixed(2)}x`,
        ),
      ],
    },
  ];
  baseModel.forecastEngine.ebitda_basis = basis;
  baseModel.forecastEngine.anchor_period_id = "LTM";
  baseModel.forecastEngine.anchor_revenue = "1000";
  baseModel.forecastEngine.anchor_closing_debt = opts.negativeCashAndDebt ? "100" : "1000";
  baseModel.forecastEngine.anchor_closing_cash = "100";
  baseModel.forecastEngine.anchor_undrawn = "100";
  if (opts.noForecast) {
    baseModel.periods = baseModel.periods.filter(
      (p) => p.group !== "base" && p.group !== "downside",
    );
    baseModel.forecastEngine.base_years = [];
    baseModel.forecastEngine.downside_years = [];
  } else if (opts.noDownside) {
    baseModel.periods = baseModel.periods.filter((p) => p.group !== "downside");
    baseModel.forecastEngine.downside_years = [];
  } else {
    baseModel.forecastEngine.base_years = baseModel.forecastEngine.base_years.map((y, i) => ({
      ...y,
      closing_cash: String(cashSeries.base[i]),
      closing_debt: String(debtSeries.base[i]),
      net_debt: String(netDebtSeries.base[i]),
    }));
    baseModel.forecastEngine.downside_years = baseModel.forecastEngine.downside_years.map(
      (y, i) => ({
        ...y,
        closing_cash: String(cashSeries.down[i]),
        closing_debt: String(debtSeries.down[i]),
        net_debt: String(netDebtSeries.down[i]),
      }),
    );
  }
  payload.model = baseModel;
  return render(
    <SnapshotApp
      payload={payload}
      initialAnalyst={opts.initialAnalyst ?? null}
      pristineDocHtml='<!doctype html><html><body><div id="root"></div><script id="credit-snapshot-data" type="application/json">{}</script><script id="credit-snapshot-analyst" type="application/json">{}</script></body></html>'
    />,
  );
}

describe("M2: Matrix rail controls, collapsible groups & armed Case Reset", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("broadcasts All to unpinned years while keeping pinned years intact and supports Reader mode", () => {
    const view = drawFullScenarioModel();
    const rail = screen.getByRole("complementary", { name: "Assumptions" });
    expect(rail).toHaveAttribute("tabindex", "0");
    expect(rail).toHaveClass("overflow-x-auto", "xl:overflow-auto", "xl:max-h-[70vh]");
    expect(rail).not.toHaveClass("max-h-[70vh]", "overflow-y-auto");
    expect(within(rail).getByRole("table").parentElement).toBe(rail);
    expect(within(rail).getByRole("columnheader", { name: "All" })).toHaveClass(
      "sticky",
      "top-0",
      "z-10",
    );

    fireEvent.change(field("Revenue growth — Y2"), { target: { value: "5" } });
    fireEvent.change(field("Revenue growth — all years"), { target: { value: "2" } });
    expect(field("Revenue growth — Y1")).toHaveValue(2);
    expect(field("Revenue growth — Y2")).toHaveValue(5);
    expect(field("Revenue growth — Y3")).toHaveValue(2);

    click("Reader");
    expect(screen.queryByRole("complementary", { name: "Assumptions" })).toBeNull();
    click("Edit");
    expect(field("Revenue growth — all years")).toHaveValue(2);
    expect(field("Revenue growth — Y2")).toHaveValue(5);
    view.unmount();

    const railModel = buildModel(false);
    const noop = () => undefined;
    render(
      <AssumptionsScrubberRail
        model={railModel}
        assumptions={{
          base: {
            deltas: { revenueGrowthPp: [2, 5, 2] },
            allDeltas: { revenueGrowthPp: 2 },
            yearOverrides: { revenueGrowthPp: { 1: 5 } },
            cashSweep: false,
          },
          downside: DEFAULT_CASE_ASSUMPTIONS,
        }}
        mode="reader"
        onCommitAssumptions={noop}
        onPreviewAssumptions={noop}
        onCommitDrag={noop}
        onHighlightKeys={noop}
        onClose={noop}
      />,
    );
    const isolatedRail = screen.getByRole("complementary", { name: "Assumptions" });
    expect(within(isolatedRail).queryByRole("spinbutton")).toBeNull();
    expect(within(isolatedRail).queryByRole("button", { name: /Clear .*Revenue/ })).toBeNull();
    expect(within(isolatedRail).queryByRole("button", { name: /Reset \d+ base/ })).toBeNull();
    const readerScrubber = within(isolatedRail).getByTitle("Revenue growth — all years");
    expect(readerScrubber).not.toHaveAttribute("aria-label");
    expect(isolatedRail).toHaveTextContent("+2");
    expect(isolatedRail).toHaveTextContent("+5");
  });

  it("toggles collapsible driver groups and collapses/reopens the Inputs rail", () => {
    draw();
    const opBtn = screen.getByRole("button", { name: "Operating" });
    expect(opBtn).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(opBtn);
    expect(opBtn).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("spinbutton", { name: "Revenue growth — all years" })).toBeNull();
    fireEvent.click(opBtn);
    expect(screen.getByRole("spinbutton", { name: "Revenue growth — all years" })).toBeVisible();

    click("Collapse Inputs panel");
    expect(screen.queryByRole("complementary", { name: "Assumptions" })).toBeNull();
    click("Inputs");
    expect(screen.getByRole("complementary", { name: "Assumptions" })).toBeInTheDocument();
  });

  it("returns focus to the Inputs or Cases toolbar toggle button when collapsing a rail", () => {
    draw();
    const inputsBtn = screen.getByRole("button", { name: "Inputs" });
    const casesBtn = screen.getByRole("button", { name: "Cases" });

    const collapseInputs = screen.getByRole("button", { name: "Collapse Inputs panel" });
    collapseInputs.focus();
    fireEvent.click(collapseInputs);
    expect(screen.queryByRole("complementary", { name: "Assumptions" })).toBeNull();
    expect(inputsBtn).toHaveFocus();

    fireEvent.click(casesBtn);
    const collapseCases = screen.getByRole("button", { name: "Collapse Cases panel" });
    collapseCases.focus();
    fireEvent.click(collapseCases);
    expect(screen.queryByRole("complementary", { name: /Scenarios/ })).toBeNull();
    expect(casesBtn).toHaveFocus();
  });

  it("requires two-step confirmation for Case Reset and auto-disarms after 3s or blur", () => {
    vi.useFakeTimers();
    draw();
    fireEvent.change(field("Revenue growth — all years"), { target: { value: "2" } });
    const resetBtn = screen.getByRole("button", { name: "Reset 1 base change" });
    expect(resetBtn).toHaveTextContent("Reset 1");
    fireEvent.click(resetBtn);
    const armed = screen.getByRole("button", { name: "Confirm reset base?" });
    expect(armed).toHaveClass("border-error-edge", "bg-error-fill", "text-error-text");

    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.queryByRole("button", { name: "Confirm reset base?" })).toBeNull();
    expect(screen.getByRole("button", { name: "Reset 1 base change" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Reset 1 base change" }));
    fireEvent.blur(screen.getByRole("button", { name: "Confirm reset base?" }));
    expect(screen.queryByRole("button", { name: "Confirm reset base?" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Reset 1 base change" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm reset base?" }));
    expect(field("Revenue growth — all years")).toHaveValue(0);

    // Also verify plural Reset label when 2 changes exist, and Reset all auto-disarm.
    fireEvent.change(field("Revenue growth — all years"), { target: { value: "2" } });
    fireEvent.change(field("Revenue growth — Y1"), { target: { value: "3" } });
    expect(screen.getByRole("button", { name: "Reset 2 base changes" })).toHaveTextContent(
      "Reset 2",
    );
    fireEvent.click(screen.getByRole("button", { name: /Reset all/ }));
    expect(screen.getByRole("button", { name: "Confirm reset?" })).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.queryByRole("button", { name: "Confirm reset?" })).toBeNull();
  });
});

describe("M2: Cases rail (ScenarioPanel)", () => {
  it("renders empty-forecast state when no forecast years exist", () => {
    drawFullScenarioModel({ noForecast: true });
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });
    expect(panel).toHaveAttribute("tabindex", "0");
    expect(panel).toHaveClass(
      "xl:max-h-[70vh]",
      "xl:overflow-y-auto",
      "snap-no-print",
      "print:hidden",
    );
    expect(panel).not.toHaveClass("max-h-[70vh]", "overflow-y-auto");
    expect(panel).toHaveTextContent(
      "No forecast years in this run — scenario and sensitivity projections require a forward model.",
    );
  });

  it("renders Best/Base/Worst table, Structuring basis note, omits Worst when absent, and tones negative cash", () => {
    const view = drawFullScenarioModel({ basis: "structuring_ebitda", noDownside: true });
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });
    expect(panel).toHaveTextContent("What-if · computed");
    expect(panel).toHaveTextContent("Ratios on Structuring EBITDA");
    expect(panel).toHaveTextContent("Illustrative upside:");
    expect(within(panel).getByRole("columnheader", { name: "Best" })).toHaveClass(
      "text-pastel-green-ink",
    );
    expect(within(panel).getByRole("columnheader", { name: "Base" })).toHaveClass("text-action");
    expect(within(panel).queryByRole("columnheader", { name: "Worst" })).toBeNull();
    view.unmount();

    drawFullScenarioModel({ negativeCashAndDebt: true });
    click("Cases");
    const panel2 = screen.getByRole("complementary", { name: /Scenarios/ });
    expect(within(panel2).getByRole("columnheader", { name: "Worst" })).toHaveClass(
      "text-pastel-red-ink",
    );
    const minCashRow = within(panel2).getByRole("row", { name: /Min cash/ });
    expect(within(minCashRow).getByText("(20.0)")).toHaveClass("text-pastel-red-ink");
  });

  it("tones null Worst cells with text-text-secondary rather than text-pastel-red-ink", () => {
    const payload = makePayload();
    const m = buildModel(false);
    m.sections = [
      ...m.sections.map((s) =>
        s.title === "Cash flow"
          ? {
              ...s,
              rows: s.rows.map((r) =>
                r.id === "r-fcf"
                  ? {
                      ...r,
                      cells: {
                        ...r.cells,
                        D1: { value: null, display: "–", traceId: null, reason: "n.a." },
                      },
                    }
                  : r,
              ),
            }
          : s,
      ),
      {
        id: "cm",
        title: "Credit metrics",
        rows: [
          row("r-ltm-eb", "LTM Adj. EBITDA", EBITDA, { editable: false }),
          {
            ...row(
              "r-nl",
              "Net leverage",
              figures([3.81, 3.16, 2.55], [4.83, 4.67, 4.5]),
              { editable: false, formatKind: "multiple" },
              (v) => `${v.toFixed(2)}x`,
            ),
            cells: {
              ...cellsFor(
                figures([3.81, 3.16, 2.55], [4.83, 4.67, 4.5]),
                (v) => `${v.toFixed(2)}x`,
              ),
              D1: { value: null, display: "–", traceId: null, reason: "n.a." },
            },
          },
        ],
      },
    ];
    payload.model = m;
    render(
      <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />,
    );
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });
    const levY1Row = within(panel).getByRole("row", { name: /Net leverage Y1/ });
    const levWorstCell = within(levY1Row).getAllByRole("cell").at(-1);
    expect(levWorstCell).toHaveTextContent("–");
    expect(levWorstCell).toHaveClass("text-text-secondary");
    expect(levWorstCell).not.toHaveClass("text-pastel-red-ink");

    const fcfRow = within(panel).getByRole("row", { name: /Cum\. FCF/ });
    const fcfWorstCell = within(fcfRow).getAllByRole("cell").at(-1);
    expect(fcfWorstCell).toHaveTextContent("–");
    expect(fcfWorstCell).toHaveClass("text-text-secondary");
    expect(fcfWorstCell).not.toHaveClass("text-pastel-red-ink");
  });

  it("switches Tornado metrics & swings with directional/neutral colours and withholds colour on negative multiples", () => {
    drawFullScenarioModel();
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });

    // Directional metric uses pastel-green-ink / pastel-red-ink
    const levBars = panel.querySelectorAll('[data-tornado-bar="true"]');
    expect(levBars.length).toBeGreaterThan(0);
    expect([...levBars].some((el) => el.className.includes("bg-pastel-green-ink"))).toBe(true);
    expect([...levBars].some((el) => el.className.includes("bg-pastel-red-ink"))).toBe(true);

    // Swing chip sizing >= 32px
    const halfSwing = within(panel).getByRole("button", { name: "±½" });
    expect(halfSwing).toHaveClass("min-h-8", "min-w-8");
    fireEvent.click(halfSwing);
    expect(halfSwing).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(within(panel).getByRole("button", { name: "±1½" }));
    expect(within(panel).getByRole("button", { name: "±1½" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Min cash is strictly direction-neutral (bg-chart-1 / bg-text-secondary, neutral read)
    fireEvent.click(within(panel).getByRole("button", { name: "Min cash" }));
    expect(within(panel).getByRole("button", { name: "Min cash" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const cashBars = panel.querySelectorAll('[data-tornado-bar="true"]');
    expect(cashBars.length).toBeGreaterThan(0);
    for (const bar of cashBars) {
      expect(bar).not.toHaveClass("bg-pastel-green-ink");
      expect(bar).not.toHaveClass("bg-pastel-red-ink");
    }
    expect(
      [...cashBars].some(
        (el) => el.className.includes("bg-chart-1") || el.className.includes("bg-text-secondary"),
      ),
    ).toBe(true);
    expect(panel.textContent).not.toMatch(/favorable|adverse/i);
  });

  it("withholds better/worse colour on negative multiples and renders dash without zero-width bar for null flanks", () => {
    // Negative net debt -> negative Net leverage; thin margin -> broken EBITDA denominator (null flank).
    const payload = makePayload();
    const m = buildModel(false);
    m.sections = [
      ...m.sections.map((s) =>
        s.title === "Balance sheet"
          ? {
              ...s,
              rows: [
                row("r-cash", "Cash", figures([1200, 1300, 1400], [900, 900, 900])),
                ...s.rows,
                row("r-nd", "Net debt", figures([-200, -300, -400], [100, 100, 100])),
              ],
            }
          : s,
      ),
      {
        id: "cm",
        title: "Credit metrics",
        rows: [
          row("r-ltm-eb", "LTM Adj. EBITDA", EBITDA, { editable: false }),
          row(
            "r-nl",
            "Net leverage",
            figures([-0.91, -1.24, -1.5], [0.1, 0.1, 0.1]),
            { editable: false, formatKind: "multiple" },
            (v) => `${v.toFixed(2)}x`,
          ),
          row(
            "r-ic",
            "Interest cover",
            figures([3.67, 4.03, 4.44], [3.0, 3.0, 3.0]),
            { editable: false, formatKind: "multiple" },
            (v) => `${v.toFixed(2)}x`,
          ),
        ],
      },
    ];
    m.forecastEngine.anchor_period_id = "LTM";
    m.forecastEngine.anchor_revenue = "1000";
    m.forecastEngine.anchor_closing_debt = "1000";
    m.forecastEngine.anchor_closing_cash = "1100";
    m.forecastEngine.anchor_undrawn = "100";
    m.forecastEngine.base_years = m.forecastEngine.base_years.map((y, i) => ({
      ...y,
      ebitda: i === 2 ? "10" : y.ebitda,
      closing_cash: String([1200, 1300, 1400][i]),
      net_debt: String(1000 - ([1200, 1300, 1400][i] ?? 0)),
    }));
    payload.model = m;
    const view1 = render(
      <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />,
    );
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });
    const bars = panel.querySelectorAll('[data-tornado-bar="true"]');
    expect(bars.length).toBeGreaterThan(0);
    for (const bar of bars) {
      expect(bar).not.toHaveClass("bg-pastel-green-ink");
      expect(bar).not.toHaveClass("bg-pastel-red-ink");
      expect(bar.getAttribute("style")).not.toContain("width: 0%");
    }
    expect(panel).toHaveTextContent("–");
    view1.unmount();

    // When both flanks are finite and sit on the same side of base (via bound clamping), neither renders "–"
    const clampedAnalyst: AnalystState = {
      schema: "credit-snapshot-analyst/1",
      initialMode: "edit",
      thesis: "",
      analystName: "",
      reviewDate: "2026-12-01",
      portfolios: {},
      inputs: {},
      evMultiple: null,
      equityValue: null,
      assumptions: {
        base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "ebitdaMarginPp", -15, 3),
        downside: DEFAULT_CASE_ASSUMPTIONS,
      },
      manualOverrides: {},
    };
    drawFullScenarioModel({ initialAnalyst: clampedAnalyst });
    click("Cases");
    const clampedPanel = screen.getByRole("complementary", { name: /Scenarios/ });
    fireEvent.click(within(clampedPanel).getByRole("button", { name: "Cum. FCF" }));
    const sensitivity = within(clampedPanel).getByRole("region", { name: "1-way sensitivity" });
    const marginRow = within(sensitivity)
      .getByText(
        (_content, node) =>
          node?.tagName === "SPAN" && /^EBITDA margin\s*\(/.test(node.textContent),
      )
      .closest("div");
    expect(marginRow?.textContent).not.toContain("–");
  });

  it("overlays stress presets without mutating inputs, and Apply to Base commits + clears preset", () => {
    drawFullScenarioModel();
    const baseRevBefore = cellAt("r-rev", "B1").textContent;
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });

    const presetBtn = within(panel).getByRole("button", { name: "Rate hike +200bps" });
    fireEvent.click(presetBtn);
    expect(presetBtn).toHaveAttribute("aria-pressed", "true");
    // Temporary lens does NOT modify ModelSheet inputs!
    expect(cellAt("r-rev", "B1").textContent).toBe(baseRevBefore);
    expect(cellAt("r-int", "B1")).not.toHaveAttribute("data-scrubbed");

    // Reset clears temporary lens
    fireEvent.click(within(panel).getByRole("button", { name: "Reset" }));
    expect(presetBtn).toHaveAttribute("aria-pressed", "false");

    // Apply to Base commits via Undo-tracked commitModel AND clears active preset immediately
    fireEvent.click(within(panel).getByRole("button", { name: "Energy price spike" }));
    fireEvent.click(within(panel).getByRole("button", { name: "Apply to Base" }));
    expect(within(panel).queryByRole("button", { name: "Apply to Base" })).not.toBeInTheDocument();
    expect(cellAt("r-ebitda", "B1")).toHaveAttribute("data-scrubbed", "true");
    expect(cellAt("r-int", "B1")).toHaveAttribute("data-scrubbed", "true");

    // Undo reverts Apply to Base cleanly
    click("Undo");
    expect(cellAt("r-ebitda", "B1")).not.toHaveAttribute("data-scrubbed");
  });
});

describe("M2: Undo/Redo, keyboard shortcuts & Checkpoints modal", () => {
  it("coalesces drag into 1 undo step, handles ⌘Z/⌘⇧Z safely, and persists across tab switches", async () => {
    draw();
    const undoBtn = screen.getByRole("button", { name: "Undo" });
    const redoBtn = screen.getByRole("button", { name: "Redo" });
    expect(undoBtn).toBeDisabled();
    expect(redoBtn).toBeDisabled();

    // Multi-frame drag coalesces into 1 Undo entry
    const revAll = field("Revenue growth — all years");
    fireEvent.pointerDown(revAll, { clientX: 100, button: 0, pointerId: 1 });
    fireEvent.pointerMove(revAll, { clientX: 108, pointerId: 1 });
    fireEvent.pointerMove(revAll, { clientX: 120, pointerId: 1 });
    fireEvent.pointerUp(revAll, { pointerId: 1 });
    expect(revAll).toHaveValue(2.5);
    expect(undoBtn).toBeEnabled();

    // Ignored inside inputs
    act(() => {
      revAll.focus();
    });
    fireEvent.keyDown(revAll, { key: "z", metaKey: true });
    expect(field("Revenue growth — all years")).toHaveValue(2.5);

    // Tab switch #model -> #snapshot -> #model retains history
    window.location.hash = "#snapshot";
    await screen.findByRole("region", { name: "Key figures" });
    window.location.hash = "#model";
    await screen.findByRole("region", { name: "Model and forecast" });

    // Outside inputs: ⌘Z undoes the whole drag in 1 step, ⌘⇧Z redoes it
    fireEvent.keyDown(document.body, { key: "z", metaKey: true });
    expect(field("Revenue growth — all years")).toHaveValue(0);
    expect(screen.getByRole("button", { name: "Redo" })).toBeEnabled();

    fireEvent.keyDown(document.body, { key: "z", metaKey: true, shiftKey: true });
    expect(field("Revenue growth — all years")).toHaveValue(2.5);

    // Reset all is undoable too!
    click(/Reset all/);
    click("Confirm reset?");
    expect(field("Revenue growth — all years")).toHaveValue(0);
    click("Undo");
    expect(field("Revenue growth — all years")).toHaveValue(2.5);

    // Ignored while TraceDrawer dialog is open
    fireEvent.click(cellAt("r-rev", "B1"));
    click(/Trace Revenue/);
    expect(screen.getByRole("dialog", { name: "Trace" })).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: "z", metaKey: true });
    expect(field("Revenue growth — all years")).toHaveValue(2.5);
    click("Close");
  });

  it("saves, restores (undoable), deletes, caps at 10 checkpoints, traps Tab, and returns focus", () => {
    const download = vi.spyOn(save, "downloadFinalizedHtml").mockReturnValue("snap.html");
    drawFullScenarioModel();

    fireEvent.change(field("Revenue growth — all years"), { target: { value: "3" } });
    const trigger = screen.getByRole("button", { name: /Checkpoints/ });
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Model checkpoints" });
    expect(dialog.closest(".z-40")).not.toBeNull();
    expect(dialog.closest(".snap-no-print.print\\:hidden")).not.toBeNull();

    // Save 11 checkpoints to verify FIFO cap at MAX_CHECKPOINTS = 10
    const nameInput = within(dialog).getByRole("textbox", { name: "Checkpoint name" });
    for (let i = 1; i <= MAX_CHECKPOINTS + 1; i += 1) {
      fireEvent.change(nameInput, { target: { value: `CP ${String(i)}` } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    }
    expect(within(dialog).queryByText("CP 1")).toBeNull();
    expect(within(dialog).getByText("CP 11")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Checkpoints/ })).toHaveTextContent(
      String(MAX_CHECKPOINTS),
    );

    // Escape closes and returns focus to trigger button
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Model checkpoints" })).toBeNull();
    expect(trigger).toHaveFocus();

    // Mutate to 0, reopen, restore CP 11 (closes modal), and verify Save HTML preserves checkpoints
    fireEvent.change(field("Revenue growth — all years"), { target: { value: "0" } });
    fireEvent.click(trigger);
    const dialog2 = screen.getByRole("dialog", { name: "Model checkpoints" });
    fireEvent.click(within(dialog2).getByRole("button", { name: "Restore CP 11" }));
    expect(screen.queryByRole("dialog", { name: "Model checkpoints" })).toBeNull();
    expect(field("Revenue growth — all years")).toHaveValue(3);

    // Delete a checkpoint
    fireEvent.click(trigger);
    const dialog3 = screen.getByRole("dialog", { name: "Model checkpoints" });
    fireEvent.click(within(dialog3).getByRole("button", { name: "Delete CP 11" }));
    expect(within(dialog3).queryByText("CP 11")).toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });

    // Save HTML persists checkpoints
    click(/^Save HTML/);
    expect(download).toHaveBeenCalledTimes(1);
    const savedState = download.mock.calls[0]?.[1];
    expect(savedState?.checkpoints?.some((cp) => cp.name === "CP 10")).toBe(true);

    // Tab focus trap inside Checkpoints modal + Reader mode hides empty Checkpoints
    fireEvent.click(trigger);
    const dialog4 = screen.getByRole("dialog", { name: "Model checkpoints" });
    const closeModalBtn = within(dialog4).getByRole("button", { name: "Close checkpoints" });
    closeModalBtn.focus();
    fireEvent.keyDown(dialog4, { key: "Tab", shiftKey: true });
    const dialogInput = within(dialog4).getByRole("textbox", { name: "Checkpoint name" });
    expect(dialog4.contains(document.activeElement)).toBe(true);
    // Delete all remaining checkpoints, close, switch to Reader -> Checkpoints button hidden
    for (const delBtn of within(dialog4).getAllByRole("button", { name: /^Delete / })) {
      fireEvent.click(delBtn);
    }
    fireEvent.keyDown(document, { key: "Escape" });
    expect(dialogInput).not.toBeInTheDocument();
    click("Reader");
    expect(screen.queryByRole("button", { name: /Checkpoints/ })).toBeNull();
  });

  it("passes serialized AnalystState with allDeltas/yearOverrides and checkpoints to Save HTML cleanly", () => {
    const baseSide = setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 2.5, 3);
    const initial: AnalystState = {
      schema: "credit-snapshot-analyst/1",
      initialMode: "edit",
      thesis: "",
      analystName: "",
      reviewDate: "2026-12-01",
      portfolios: {},
      inputs: {},
      evMultiple: null,
      equityValue: null,
      assumptions: { base: baseSide, downside: DEFAULT_CASE_ASSUMPTIONS },
      manualOverrides: {},
      checkpoints: [
        {
          id: "cp-1",
          name: "Saved view",
          at: "2026-12-16T00:00:00Z",
          assumptions: { base: baseSide, downside: DEFAULT_CASE_ASSUMPTIONS },
          manualOverrides: {},
        },
      ],
    };
    drawFullScenarioModel({ initialAnalyst: initial });
    expect(field("Revenue growth — all years")).toHaveValue(2.5);
    expect(screen.getByRole("button", { name: /Checkpoints/ })).toHaveTextContent("1");
  });

  it("moves focus cleanly to the next remaining checkpoint row on delete and to the name input when none remain", () => {
    drawFullScenarioModel();
    fireEvent.click(screen.getByRole("button", { name: /Checkpoints/ }));
    const dialog = screen.getByRole("dialog", { name: "Model checkpoints" });
    const nameInput = within(dialog).getByRole("textbox", { name: "Checkpoint name" });

    for (const name of ["First", "Second", "Third"]) {
      fireEvent.change(nameInput, { target: { value: name } });
      fireEvent.click(within(dialog).getByRole("button", { name: "Save" }));
    }

    const delThird = within(dialog).getByRole("button", { name: "Delete Third" });
    delThird.focus();
    fireEvent.click(delThird);
    expect(within(dialog).getByRole("button", { name: "Restore Second" })).toHaveFocus();
    expect(document.activeElement).not.toBe(document.body);

    const delFirst = within(dialog).getByRole("button", { name: "Delete First" });
    delFirst.focus();
    fireEvent.click(delFirst);
    expect(within(dialog).getByRole("button", { name: "Restore Second" })).toHaveFocus();

    const delSecond = within(dialog).getByRole("button", { name: "Delete Second" });
    delSecond.focus();
    fireEvent.click(delSecond);
    expect(within(dialog).getByRole("textbox", { name: "Checkpoint name" })).toHaveFocus();
  });
});

describe("M2: Export CSV, Expand/Collapse all, invalid edit reset, paste status & cell flash", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("triggers downloadModelCsv when clicking Export CSV and toggles Expand/Collapse all", () => {
    const csvSpy = vi.spyOn(exportCsv, "downloadModelCsv").mockReturnValue("northbridge-model.csv");
    draw();
    click("Collapse all");
    expect(queryCell("r-yoy", "B1")).toBeNull();
    click("Expand all");
    expect(queryCell("r-yoy", "B1")).not.toBeNull();

    click("Export CSV");
    expect(csvSpy).toHaveBeenCalledTimes(1);
    expect(csvSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        scenarioLabel: "Base + Downside",
      }),
    );
  });

  it("resets FormulaBar input on invalid non-empty commit and auto-dismisses alert, ignoring blank/dash", () => {
    vi.useFakeTimers();
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    const box = screen.getByRole("textbox", { name: "Cell value" });
    fireEvent.change(box, { target: { value: "abc" } });
    press(box, "Enter");

    expect(screen.getByRole("alert")).toHaveTextContent(/not a valid number/i);
    expect(screen.getByRole("textbox", { name: "Cell value" })).toHaveValue("1,100.0");

    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(screen.queryByRole("alert")).toBeNull();

    // Blank or dash does NOT raise alert
    fireEvent.change(screen.getByRole("textbox", { name: "Cell value" }), {
      target: { value: "–" },
    });
    press(screen.getByRole("textbox", { name: "Cell value" }), "Enter");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("renders a single timed paste role=status and flashes changed cells unless reduced motion", () => {
    vi.useFakeTimers();
    draw();
    fireEvent.click(cellAt("r-rev", "B1"));
    fireEvent.paste(cellAt("r-rev", "B1"), {
      clipboardData: { getData: () => "1400\t1500" },
    });
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(cellAt("r-rev", "B1")).toHaveClass("bg-pastel-amber-fill");
    act(() => {
      vi.advanceTimersByTime(450);
    });
    expect(cellAt("r-rev", "B1")).not.toHaveClass("bg-pastel-amber-fill");
    act(() => {
      vi.advanceTimersByTime(3100);
    });
    expect(screen.queryByRole("status")).toBeNull();

    // Reduced motion skips cell flash
    const prevDescriptor = Object.getOwnPropertyDescriptor(window, "matchMedia");
    Object.defineProperty(window, "matchMedia", {
      configurable: true,
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: query === "(prefers-reduced-motion: reduce)",
        media: query,
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });
    try {
      enter("r-rev", "B2", "1600");
      expect(cellAt("r-rev", "B2")).not.toHaveClass("bg-pastel-amber-fill");
    } finally {
      if (prevDescriptor === undefined) {
        Reflect.deleteProperty(window, "matchMedia");
      } else {
        Object.defineProperty(window, "matchMedia", prevDescriptor);
      }
    }
  });
});

describe("Pre-merge fix round 1", () => {
  it("M1 + L-2: ScenarioPanel renders neutral negative-multiple Tornado read and omits unavailable Best-case drivers", () => {
    const payload = makePayload();
    const m = buildModel(false);
    m.periods = [period("LTM", "ltm"), period("B1", "base", "Y1")];
    m.sections = [
      ...m.sections.map((s) =>
        s.title === "Balance sheet"
          ? {
              ...s,
              rows: [
                row("r-cash", "Cash", figures([300], [])),
                row("r-debt", "Total debt", figures([100], [])),
                row("r-nd", "Net debt", figures([-200], [])),
              ],
            }
          : s,
      ),
      {
        id: "cm",
        title: "Credit metrics",
        rows: [
          row("r-ltm-eb", "LTM Adj. EBITDA", figures([100], []), { editable: false }),
          row(
            "r-nl",
            "Net leverage",
            figures([-2.0], []),
            { editable: false, formatKind: "multiple" },
            (v) => `${v.toFixed(2)}x`,
          ),
          row(
            "r-ic",
            "Interest cover",
            figures([20.0], []),
            { editable: false, formatKind: "multiple" },
            (v) => `${v.toFixed(2)}x`,
          ),
        ],
      },
    ];
    m.forecastEngine.anchor_period_id = "LTM";
    m.forecastEngine.anchor_revenue = "1000";
    m.forecastEngine.anchor_closing_debt = null;
    m.forecastEngine.anchor_closing_cash = "240";
    m.forecastEngine.anchor_undrawn = "100";
    m.forecastEngine.downside_mode = "none";
    m.forecastEngine.downside_years = [];
    m.forecastEngine.base_years = [
      {
        period_id: "B1",
        revenue: "1000",
        ebitda: "100",
        interest: "5",
        tax_wc: "15",
        cfo: "80",
        capex: null,
        fcf: "80",
        closing_debt: "100",
        closing_cash: "300",
        undrawn: "100",
        liquidity: "400",
        net_debt: "-200",
        drivers: {},
      },
    ];
    payload.model = m;
    render(
      <SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />,
    );
    click("Cases");
    const panel = screen.getByRole("complementary", { name: /Scenarios/ });
    expect(panel).toHaveTextContent(
      "Illustrative upside: Base +2.5pp revenue growth, +1.0pp EBITDA margin.",
    );
    expect(panel).not.toHaveTextContent("capex");
    expect(panel).not.toHaveTextContent("−50bps rate");

    const sensitivity = within(panel).getByRole("region", { name: "1-way sensitivity" });
    expect(sensitivity).toHaveTextContent(/exit net leverage/i);
    expect(sensitivity).toHaveTextContent(/higher/);
    expect(sensitivity).toHaveTextContent(/lower/);
    expect(sensitivity.textContent).not.toMatch(/adverse|upside|skew/i);
  });

  it(
    "B07-F10 suppresses sliver bars and better/worse words when a side rounds to the same text as Base",
    () => {
      const f = (n: number) => figures([n, n, n], [n, n, n]);
      const s: Record<string, Series> = { "r-rev": f(100), "r-ebitda": f(1000), "r-tax": f(0) };
      const byId: Record<string, Series> = { ...s, "r-cfo": f(4), "r-capex": f(4), "r-fcf": f(0) };
      const mult = (v: number) => `${v.toFixed(2)}x`;
      const nl = figures([2.504, 2.504, 2.504], [4.5, 4.5, 4.5]);
      const opt = { editable: false, formatKind: "multiple" } as const;
      const base = { revenue: "100", ebitda: "1000", tax_wc: "0", cfo: "4", capex: "4", fcf: "0" };
      const bs = { closing_cash: "100", closing_debt: "2604", net_debt: "2504" };
      draw(false, (m) => {
        m.sections = [
          ...m.sections.map((sec) => ({
            ...sec,
            rows:
              sec.title === "Balance sheet"
                ? [
                    row("r-cash", "Cash", f(100)),
                    row("r-debt", "Total debt", f(2604)),
                    row("r-nd", "Net debt", f(2504)),
                  ]
                : sec.rows.map((r) => {
                    const series = byId[r.id];
                    return series ? row(r.id, r.label, series) : r;
                  }),
          })),
          {
            id: "cm",
            title: "Credit metrics",
            rows: [
              row("r-ltm-eb", "LTM Adj. EBITDA", f(1000), { editable: false }),
              row("r-nl", "Net leverage", nl, opt, mult),
            ],
          },
        ];
        Object.assign(m.forecastEngine, {
          anchor_period_id: "LTM",
          anchor_revenue: "100",
          anchor_closing_debt: "2604",
          anchor_closing_cash: "100",
          anchor_undrawn: "100",
          base_years: m.forecastEngine.base_years.map((y) => ({ ...y, ...base, ...bs })),
        });
      });
      click("Cases");
      const panel = screen.getByRole("complementary", { name: /Scenarios/ });
      expect(within(panel).getByText("Base 2.50x")).toBeVisible();
      const capexRow = within(panel)
        .getByText(/^Capex % rev/, { selector: "span" })
        .closest("div")?.parentElement;
      if (!capexRow) throw new Error("Capex % rev row not found");
      const header = capexRow.firstElementChild;
      if (!header) throw new Error("Capex % rev header not found");
      const [left = "", right = ""] = header.textContent.split("·");
      expect(left).toContain("2.50x");
      expect(left).not.toMatch(/\bbetter\b|\bworse\b/);
      expect(right).toContain("2.51x");
      expect(right).toMatch(/\bworse\b/);
      const rowBars = capexRow.querySelectorAll('[data-tornado-bar="true"]');
      expect(rowBars).toHaveLength(1);
      expect(rowBars[0]?.getAttribute("style")).toContain("left: 50%");
      expect(rowBars[0]).toHaveClass("bg-pastel-red-ink");
    },
  );

  it("L5: supports Ctrl+Y for Redo alongside Ctrl+Shift+Z and exposes updated tooltips", () => {
    draw();
    expect(screen.getByRole("button", { name: "Undo" })).toHaveAttribute(
      "title",
      "Undo (⌘Z / Ctrl+Z)",
    );
    expect(screen.getByRole("button", { name: "Redo" })).toHaveAttribute(
      "title",
      "Redo (⌘⇧Z / Ctrl+Y)",
    );

    const revAll = field("Revenue growth — all years");
    fireEvent.change(revAll, { target: { value: "2" } });
    expect(revAll).toHaveValue(2);

    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
    expect(revAll).toHaveValue(0);

    // Ignored while focused inside an input
    act(() => {
      revAll.focus();
    });
    fireEvent.keyDown(revAll, { key: "y", ctrlKey: true });
    expect(revAll).toHaveValue(0);

    // Works from document body
    fireEvent.keyDown(document.body, { key: "y", ctrlKey: true });
    expect(revAll).toHaveValue(2);
  });

  it("L6: preserves accessible Driver columnheader name when Reset button is visible", () => {
    draw();
    const rail = screen.getByRole("complementary", { name: "Assumptions" });
    expect(within(rail).getByRole("columnheader", { name: "Driver" })).toBeInTheDocument();

    fireEvent.change(field("Revenue growth — all years"), { target: { value: "2" } });
    const resetBtn = screen.getByRole("button", { name: "Reset 1 base change" });
    expect(resetBtn).toBeInTheDocument();
    expect(within(rail).getByRole("columnheader", { name: /Driver/ })).toBeInTheDocument();

    fireEvent.click(resetBtn);
    expect(screen.getByRole("button", { name: "Confirm reset base?" })).toBeInTheDocument();
    expect(within(rail).getByRole("columnheader", { name: /Driver/ })).toBeInTheDocument();
  });

  it("L-1: aligns yearSupplied preconditions for zero revenue and opening debt", () => {
    draw(false, (model) => {
      // Y1 has anchor_closing_debt: null (default in buildModel), while Y2 has B1 closing_debt = "1000".
      // Set Y1 revenue to "0" so margin, capex, and tax_wc ratios are undefined on Y1.
      const b1 = model.forecastEngine.base_years[0];
      if (b1 !== undefined) b1.revenue = "0";
    });

    expect(field("Effective interest rate — Y1")).toBeDisabled();
    expect(field("Effective interest rate — Y2")).toBeEnabled();
    expect(field("Effective interest rate — all years")).toBeEnabled();

    expect(field("Adj. EBITDA margin — Y1")).toBeDisabled();
    expect(field("Capex % revenue — Y1")).toBeDisabled();
    expect(field("Cash taxes & WC — Y1")).toBeDisabled();
    expect(field("Adj. EBITDA margin — Y2")).toBeEnabled();
    expect(field("Capex % revenue — Y2")).toBeEnabled();
    expect(field("Cash taxes & WC — Y2")).toBeEnabled();
  });

  it("L-5: makes Saved checkpoints list keyboard-scrollable in Reader mode with clean Tab wrap", () => {
    const noop = () => undefined;
    render(
      <ModelHistoryControls
        canUndo={false}
        canRedo={false}
        readOnly
        checkpoints={[
          {
            id: "cp-reader-1",
            name: "Reader view",
            at: "2026-12-16T00:00:00Z",
            assumptions: {
              base: DEFAULT_CASE_ASSUMPTIONS,
              downside: DEFAULT_CASE_ASSUMPTIONS,
            },
            manualOverrides: {},
          },
        ]}
        onUndo={noop}
        onRedo={noop}
        onSaveCheckpoint={noop}
        onRestoreCheckpoint={noop}
        onDeleteCheckpoint={noop}
      />,
    );
    click(/Checkpoints/);
    const dialog = screen.getByRole("dialog", { name: "Model checkpoints" });
    const list = within(dialog).getByRole("list", { name: "Saved checkpoints" });
    expect(list).toHaveAttribute("tabindex", "0");

    const closeBtn = within(dialog).getByRole("button", { name: "Close checkpoints" });
    expect(closeBtn).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(list).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(closeBtn).toHaveFocus();
  });
});

describe("F1-S3: ModelTab and ModelSheet Reader purity", () => {
  it("hides workbench chrome, sticky/grid attrs, and As reported; forces horizon & caption", () => {
    const view = draw(false, (model) => {
      model.asReportedTables = [
        {
          title: "Reported debt",
          columns: ["FY24"],
          rows: [
            {
              label: "Senior notes",
              cells: { FY24: { value: "5", display: "5.0", traceId: "t.profile", reason: null } },
            },
          ],
        },
      ];
    });
    click("Reader");
    const section = screen.getByRole("region", { name: "Model and forecast" });
    expect(section.querySelectorAll("button, input")).toHaveLength(0);
    expect(screen.queryByTestId("reader-edits-disclosure")).toBeNull();
    expect(screen.queryByTestId("scenario-summary")).toBeNull();
    expect(screen.queryByText("Select a cell to see how it is worked.")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "Assumptions" })).toBeNull();
    expect(screen.queryByRole("complementary", { name: /Scenarios/ })).toBeNull();
    expect(screen.queryByText("As reported")).toBeNull();
    expect(screen.queryByText("Reported debt")).toBeNull();
    expect(queryCell("r-yoy", "B1")).not.toBeNull();
    expect(queryCell("r-rep", "B1")).toBeNull();

    const gridRegion = screen.getByRole("region", { name: "Model grid" });
    expect(gridRegion).toHaveClass("overflow-x-auto", "print:overflow-visible");
    expect(gridRegion).not.toHaveClass("max-h-[70vh]");
    expect(gridRegion).not.toHaveClass("overflow-auto");
    expect(gridRegion).not.toHaveClass("overflow-visible");
    expect(gridRegion).not.toHaveAttribute("tabindex");
    expect(within(gridRegion).queryByRole("grid")).toBeNull();
    expect(within(gridRegion).queryByRole("gridcell")).toBeNull();
    expect(section.innerHTML).not.toMatch(/\b(sticky|top-0|top-8|left-0|left-10|z-20|z-30)\b/);

    click("Edit");
    click("Base only");
    click("Show quarters");
    click("Collapse Revenue");
    click("As reported");
    click("Cases");
    expect(queryCell("r-rev", "D1")).toBeNull();
    expect(queryCell("r-rev", "Q1")).not.toBeNull();
    expect(queryCell("r-yoy", "B1")).toBeNull();
    expect(queryCell("r-rep", "B1")).not.toBeNull();

    enter("r-rev", "B1", "1400");
    click("Inputs");
    drag("Adj. EBITDA margin — all years", 100, 108);
    fireEvent.pointerUp(field("Adj. EBITDA margin — all years"), { pointerId: 1 });
    // Leave an inline edit open on B2 and switch directly to Reader.
    fireEvent.click(cellAt("r-rev", "B2"));
    press(cellAt("r-rev", "B2"), "Enter");
    expect(screen.getByRole("textbox", { name: "Edit Revenue" })).toBeInTheDocument();

    click("Reader");
    expect(section.querySelectorAll("button, input")).toHaveLength(0);
    expect(queryCell("r-rev", "B1")).not.toBeNull();
    expect(queryCell("r-rev", "D1")).not.toBeNull();
    expect(queryCell("r-rev", "Q1")).not.toBeNull();
    expect(queryCell("r-yoy", "B1")).not.toBeNull();
    expect(queryCell("r-rep", "B1")).toBeNull();

    const overriddenCell = cellAt("r-rev", "B1");
    expect(overriddenCell).toHaveAttribute("data-cell", "r-rev:B1");
    expect(overriddenCell).toHaveAttribute("data-overridden", "true");
    expect(overriddenCell).toHaveClass("text-pastel-amber-ink");
    expect(overriddenCell).not.toHaveClass(
      "cursor-cell",
      "ring-1",
      "ring-2",
      "bg-surface-selected",
      "bg-pastel-amber-fill",
    );
    expect(overriddenCell).not.toHaveAttribute("role");
    expect(overriddenCell).not.toHaveAttribute("tabindex");
    expect(overriddenCell).not.toHaveAttribute("aria-selected");
    expect(overriddenCell.querySelector(".border-dotted")).toBeNull();

    const scrubbedCell = cellAt("r-ebitda", "B1");
    expect(scrubbedCell).toHaveAttribute("data-scrubbed", "true");
    expect(scrubbedCell).toHaveClass("text-pastel-amber-ink");

    const note = screen.getByTestId("reader-edits-disclosure");
    expect(note).toHaveTextContent(
      "Contains analyst edits layered over the immutable run baseline.",
    );
    expect(screen.queryByText(/Highlighted amber figures reflect analyst edits/)).toBeNull();
    expect(note).toHaveClass("text-xs", "text-pastel-amber-ink");
    expect(note).not.toHaveClass("bg-pastel-amber-fill", "border-warning-edge");

    click("Edit");
    expect(screen.queryByRole("textbox", { name: "Edit Revenue" })).toBeNull();
    view.unmount();

    // <= 4 quarters show automatically in Reader even if hidden in Edit.
    draw(false, (model) => {
      model.periods = model.periods.filter((p) => p.id !== "Q4" && p.id !== "Q5");
    });
    click("Show quarters");
    expect(queryCell("r-rev", "Q1")).toBeNull();
    click("Reader");
    expect(queryCell("r-rev", "Q1")).not.toBeNull();
  });
});

describe("ICS-10 full quarterly horizon", () => {
  // U-19 frozen independent example. Use the written display precision from the model fixture.
  const quarters = ["Q1-24", "Q2-24", "Q3-24", "Q4-24", "Q1-25", "Q2-25"];
  const revenue = ["100.0", "110.0", "0.0", "130.0", "135.0", "141.0"];

  function drawQuarters() {
    draw(false, (model) => {
      model.periods = [
        ...quarters.map((id) => period(id, "quarterly")),
        ...model.periods.filter((p) => p.group !== "quarterly"),
      ];
      const income = model.sections.find((section) => section.title === "Income statement");
      const revenueRow = income?.rows.find((r) => r.id === "r-rev");
      const ebitdaRow = income?.rows.find((r) => r.id === "r-ebitda");
      if (revenueRow === undefined || ebitdaRow === undefined) {
        throw new Error("Expected the income statement fixture");
      }
      const written = (value: string, display: string): ModelCell => ({
        value,
        display,
        traceId: "t.profile",
        reason: null,
      });
      revenueRow.cells = {
        ...revenueRow.cells,
        ...Object.fromEntries(
          quarters.map((id, i) => {
            const display = revenue[i];
            if (display === undefined) throw new Error(`Expected written revenue for ${id}`);
            return [id, written(display.slice(0, -2), display)];
          }),
        ),
      };
      ebitdaRow.cells = {
        ...ebitdaRow.cells,
        "Q2-24": written("22", "22.0"),
        "Q3-24": { value: null, display: "–", traceId: null, reason: "not in handoff" },
        "Q4-24": written("26", "26.0"),
      };
    });
  }

  function expectFullHorizon() {
    const region = screen.getByRole("region", { name: "Model grid" });
    const heads = within(region).getAllByRole("columnheader");
    expect(
      heads.map((head) => head.textContent.trim()).filter((label) => /^Q\d-/.test(label)),
    ).toEqual(quarters);
    expect(quarters.map((id) => cellAt("r-rev", id).textContent)).toEqual(revenue);
    expect(cellAt("r-ebitda", "Q2-24").textContent).toBe("22.0");
    expect(cellAt("r-ebitda", "Q3-24").textContent).toBe("–");
    expect(cellAt("r-ebitda", "Q4-24").textContent).toBe("26.0");
    expect(cellAt("r-rev", "B1").textContent).toBe("1,100.0");
    expect(cellAt("r-rev", "D1").textContent).toBe("1,000.0");
    expect(cellAt("r-yoy", "B1")).toBeInTheDocument();
  }

  function expectPrintedHorizon() {
    // The CSS-only print tables are hidden in jsdom. Read their markup, not the screen grid.
    const tables = document.querySelectorAll<HTMLTableElement>(".snap-model-print table");
    const rowValues = (table: HTMLTableElement, label: string) => {
      const row = Array.from(table.rows).find(
        (row) => row.cells.item(0)?.textContent.trim() === label,
      );
      if (row === undefined) throw new Error(`Printed line item is missing: ${label}`);
      return Array.from(row.querySelectorAll("td"), (cell) => cell.textContent.trim());
    };
    const columns = Array.from(tables).flatMap((table) => {
      const [lineItem, ...periods] = Array.from(
        table.querySelectorAll('thead th[scope="col"]'),
        (header) => header.textContent.trim(),
      );
      expect(lineItem).toBe("Line item");
      const groups = Array.from(
        table.querySelectorAll<HTMLTableCellElement>('thead th[scope="colgroup"]'),
      ).flatMap((header) =>
        Array.from({ length: header.colSpan }, () => header.textContent.trim()),
      );
      const revenues = rowValues(table, "Revenue");
      const ebitda = rowValues(table, "Adj. EBITDA");
      expect(groups).toHaveLength(periods.length);
      expect(revenues).toHaveLength(periods.length);
      expect(ebitda).toHaveLength(periods.length);
      return periods.map((period, i) => ({
        period,
        group: groups[i],
        revenue: revenues[i],
        ebitda: ebitda[i],
      }));
    });
    expect(columns.map(({ group, period }) => [group, period])).toEqual([
      ...quarters.map((quarter) => ["Quarterly", quarter]),
      ["Historic", "FY25"],
      ["LTM", "LTM"],
      ["Base case", "Y1"],
      ["Base case", "Y2"],
      ["Base case", "Y3"],
      ["Downside case", "Y1"],
      ["Downside case", "Y2"],
      ["Downside case", "Y3"],
    ]);
    expect(columns.map((column) => column.revenue)).toEqual([
      ...revenue,
      "–",
      "–",
      "1,100.0",
      "1,210.0",
      "1,331.0",
      "1,000.0",
      "1,000.0",
      "1,000.0",
    ]);
    expect(columns.slice(1, 4).map((column) => column.ebitda)).toEqual(["22.0", "–", "26.0"]);
  }

  it("shows all published quarters in Reader with no prior Edit expansion", () => {
    drawQuarters();
    click("Reader");
    expectFullHorizon();
  });

  it("restores the full Reader horizon when leaving a collapsed Edit view", () => {
    drawQuarters();
    click("Show quarters");
    expect(cellAt("r-rev", "Q2-25").textContent).toBe("141.0");
    click("Show quarters");
    click("Base only");
    click("Collapse Revenue");
    expect(queryCell("r-rev", "Q2-25")).toBeNull();
    expect(queryCell("r-rev", "D1")).toBeNull();
    expect(queryCell("r-yoy", "B1")).toBeNull();
    click("Reader");
    expectFullHorizon();
  });

  it("prints all quarters from collapsed Edit with the analyst-edit disclosure", () => {
    vi.useFakeTimers();
    const print = vi.spyOn(window, "print").mockImplementation(() => {
      expectFullHorizon();
      expectPrintedHorizon();
      expect(screen.getByTestId("reader-edits-disclosure")).toHaveTextContent(
        "Contains analyst edits layered over the immutable run baseline.",
      );
    });
    try {
      drawQuarters();
      click("Downside only");
      click("Collapse Revenue");
      enter("r-debt", "D1", "1200");
      expect(queryCell("r-yoy", "D1")).toBeNull();
      expect(queryCell("r-rev", "Q2-25")).toBeNull();
      expect(queryCell("r-rev", "B1")).toBeNull();
      click("Print");
      act(() => {
        vi.advanceTimersByTime(100);
      });
      expect(print).toHaveBeenCalledOnce();
      expect(queryCell("r-rev", "Q2-25")).toBeNull();
    } finally {
      print.mockRestore();
      vi.useRealTimers();
    }
  });
});

const modelSources = import.meta.glob<string>(
  [
    "./{ModelTab,AssumptionsScrubberRail,ScenarioPanel,ModelHistoryControls,ScrubberField,ModelSheet,FormulaBar}.tsx",
    "../SnapshotApp.tsx",
  ],
  { query: "?raw", import: "default", eager: true },
);

describe("M2 static guard: colours, weights, glyphs & provenance isolation", () => {
  it("writes zero hex literals, raw colour functions, bold/700 weights, sub-12px classes, unicode glyphs, .xlsx, or CP-* strings", () => {
    expect(Object.keys(modelSources)).toHaveLength(8);
    for (const [file, text] of Object.entries(modelSources)) {
      expect(text, file).not.toMatch(
        /#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla|oklch|color-mix)\s*\(|\bfont-bold\b|\bfont-\[700\]|\bfontWeight\b|\bfont-weight\b|\b700\b|\btext-\[(?:[0-9]|1[01])(?:\.[0-9]+)?px\]/u,
      );
      expect(text, file).not.toMatch(/[▲▼▸▾↔↶↷⚑✕]/u);
      expect(text, file).not.toMatch(/\bCP-[A-Z0-9-]+\b|Built from/u);
      expect(text, file).not.toMatch(/\.xlsx\b/iu);
    }
  });
});
