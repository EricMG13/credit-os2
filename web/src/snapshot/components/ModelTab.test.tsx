// The Model tab, drawn inside the Snapshot. The figures are a small hand-worked run: the Base case
// grows revenue 10% a year on a 20% margin, the Downside case is flat. Expected figures are worked
// by hand from the forward model's year rule, never read back from the engine.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SnapshotApp } from "../SnapshotApp";
import type {
  ForecastYearBaseline,
  ModelCell,
  ModelPeriod,
  ModelRow,
  SnapshotPayload,
} from "../types";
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
    drag("Revenue growth", 100, 120);
    // 20px is five steps of 0.5 points; year one is 1,100 × 1.025.
    expect(field("Revenue growth")).toHaveValue(2.5);
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,127.5");
    expect(cellAt("r-rev", "D1")).toHaveTextContent("1,000.0");
    expect(cellAt("r-rev", "B1")).toHaveAttribute("data-highlighted", "true");
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    expect(cellAt("r-rev", "B1")).not.toHaveAttribute("data-highlighted");
  });

  it("treats a small move as a click that focuses the box", () => {
    draw();
    drag("Revenue growth", 100, 101);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    expect(field("Revenue growth")).toHaveValue(0);
    expect(field("Revenue growth")).toHaveFocus();
  });

  it("resets on double-click and on the reset button", () => {
    draw();
    drag("Revenue growth", 100, 120);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    expect(screen.getByRole("button", { name: "Reset Revenue growth" })).toHaveClass(
      "min-h-8",
      "min-w-8",
    );
    click("Reset Revenue growth");
    expect(field("Revenue growth")).toHaveValue(0);
    drag("Revenue growth", 100, 120);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    fireEvent.doubleClick(field("Revenue growth"));
    expect(field("Revenue growth")).toHaveValue(0);
  });

  it("edits each case and each year on its own", () => {
    draw();
    drag("Revenue growth", 100, 120);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    click("Downside");
    expect(field("Revenue growth")).toHaveValue(0);
    drag("Revenue growth", 100, 108);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    expect(field("Revenue growth")).toHaveValue(1);
    click("Base");
    expect(field("Revenue growth")).toHaveValue(2.5);
    click("Y1");
    fireEvent.change(field("Revenue growth"), { target: { value: "3" } });
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,133.0");
    // Year two kept the 2.5 the All scope gave it.
    click("Y2");
    expect(field("Revenue growth")).toHaveValue(2.5);
    click("Y1");
    expect(field("Revenue growth")).toHaveValue(3);
  });

  it("disables a driver whose baseline account the run does not supply", () => {
    draw(true);
    expect(field("Capex % revenue")).toBeEnabled();
    click("Downside");
    expect(field("Capex % revenue")).toBeDisabled();
    expect(screen.getAllByTitle("Not supplied in this run's forecast").length).toBeGreaterThan(0);
  });

  it("G-M1: guards releasePointerCapture on uncaptured pointerUp and pointerCancel", () => {
    draw();
    const box = field("Revenue growth");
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

  it("resets every override at once", () => {
    draw();
    enter("r-rev", "B1", "1400");
    click(/Reset all overrides/);
    expect(cellAt("r-rev", "B1")).toHaveTextContent("1,100.0");
    expect(screen.queryByRole("button", { name: /Reset all overrides/ })).not.toBeInTheDocument();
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
    drag("Revenue growth", 100, 120);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });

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
    const box = field("Revenue growth");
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

  it("Q-3: the scroll region is named and focusable; the formula text has a title", () => {
    draw();
    const region = screen.getByRole("region", { name: "Model grid" });
    expect(region).toHaveAttribute("tabindex", "0");
    fireEvent.click(cellAt("r-rev", "B1"));
    expect(screen.getByText("Baseline run figure")).toHaveAttribute("title", "Baseline run figure");
  });

  it("S-3: As reported rows are hidden from print", () => {
    draw();
    click("As reported");
    expect(cellAt("r-rep", "B1").closest("tr")).toHaveClass("print:hidden");
  });

  it("S-5: the reset badge counts scrubbed drivers too", () => {
    draw();
    drag("Revenue growth", 100, 120);
    fireEvent.pointerUp(field("Revenue growth"), { pointerId: 1 });
    expect(screen.getByRole("button", { name: /Reset all overrides/ })).toHaveTextContent("1");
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

  it("S-4: All scope shows a driver as changed when any year moved", () => {
    draw();
    click("Y2");
    fireEvent.change(field("Revenue growth"), { target: { value: "2" } });
    click("All");
    expect(screen.getByRole("button", { name: "Reset Revenue growth" })).toBeInTheDocument();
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
    view.unmount();

    draw();
    const sweep = screen.getByRole("checkbox", { name: "Automatic cash sweep" });
    expect(sweep).toBeEnabled();
    fireEvent.click(sweep);
    expect(screen.getByRole("button", { name: "Copy Base to Downside" }).parentElement).toHaveClass(
      "flex-col",
    );
    expect(screen.getByRole("button", { name: "Copy Base to Downside" })).not.toHaveClass("flex-1");
    expect(screen.getByRole("button", { name: "Reset case" })).not.toHaveClass("flex-1");
  });
});
