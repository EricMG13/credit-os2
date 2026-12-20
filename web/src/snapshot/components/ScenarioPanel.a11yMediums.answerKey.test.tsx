// Answer key M8 of the 2026-12-19 a11y Mediums (spec v2): a tornado side's printed value is followed
// by "better" or "worse" only where that side draws a green or red bar. Neutral bars and sides with
// no bar get no word. The fixtures are the "Cases rail" ones of ModelTab.test.tsx, hand-worked there.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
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

function year(id: string, i: number, base: boolean): ForecastYearBaseline {
  const pick = (series: Series) => String((base ? series.base : series.down)[i]);
  return {
    period_id: id,
    revenue: pick(REVENUE),
    ebitda: pick(EBITDA),
    interest: pick(INTEREST),
    tax_wc: pick(TAX),
    cfo: pick(CFO),
    capex: pick(CAPEX),
    fcf: pick(FCF),
    closing_debt: "1000",
    closing_cash: "100",
    undrawn: "100",
    liquidity: "200",
    net_debt: "900",
    drivers: {},
  };
}

function buildModel(): Model {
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
      base_years: ["B1", "B2", "B3"].map((id, i) => year(id, i, true)),
      downside_years: ["D1", "D2", "D3"].map((id, i) => year(id, i, false)),
    },
  };
}

const multiple = (v: number) => `${v.toFixed(2)}x`;

/** The "drawFullScenarioModel()" default of ModelTab.test.tsx: positive net leverage, a directional metric. */
function directionalModel(): Model {
  const model = buildModel();
  const cash = figures([161, 234.1, 320.51], [130, 160, 190]);
  const debt = figures([1000, 1000, 1000], [1000, 1000, 1000]);
  const netDebt = figures(
    debt.base.map((d, i) => d - (cash.base[i] ?? 0)),
    debt.down.map((d, i) => d - (cash.down[i] ?? 0)),
  );
  model.sections = [
    ...model.sections.map((s) =>
      s.title === "Balance sheet"
        ? {
            ...s,
            rows: [
              row("r-cash", "Cash", cash),
              row("r-debt", "Total debt", debt),
              row("r-nd", "Net debt", netDebt),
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
          figures([3.81, 3.16, 2.55], [4.83, 4.67, 4.5]),
          { editable: false, formatKind: "multiple" },
          multiple,
        ),
        row(
          "r-ic",
          "Interest cover",
          figures([3.67, 4.03, 4.44], [3.0, 3.0, 3.0]),
          { editable: false, formatKind: "multiple" },
          multiple,
        ),
      ],
    },
  ];
  const engine = model.forecastEngine;
  engine.anchor_period_id = "LTM";
  engine.anchor_revenue = "1000";
  engine.anchor_closing_debt = "1000";
  engine.anchor_closing_cash = "100";
  engine.anchor_undrawn = "100";
  engine.base_years = engine.base_years.map((y, i) => ({
    ...y,
    closing_cash: String(cash.base[i]),
    closing_debt: String(debt.base[i]),
    net_debt: String(netDebt.base[i]),
  }));
  engine.downside_years = engine.downside_years.map((y, i) => ({
    ...y,
    closing_cash: String(cash.down[i]),
    closing_debt: String(debt.down[i]),
    net_debt: String(netDebt.down[i]),
  }));
  return model;
}

/** The "negative multiples" fixture of ModelTab.test.tsx: negative net debt, so negative net leverage. */
function negativeMultipleModel(): Model {
  const model = buildModel();
  model.sections = [
    ...model.sections.map((s) =>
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
          multiple,
        ),
        row(
          "r-ic",
          "Interest cover",
          figures([3.67, 4.03, 4.44], [3.0, 3.0, 3.0]),
          { editable: false, formatKind: "multiple" },
          multiple,
        ),
      ],
    },
  ];
  const engine = model.forecastEngine;
  engine.anchor_period_id = "LTM";
  engine.anchor_revenue = "1000";
  engine.anchor_closing_debt = "1000";
  engine.anchor_closing_cash = "1100";
  engine.anchor_undrawn = "100";
  engine.base_years = engine.base_years.map((y, i) => ({
    ...y,
    ebitda: i === 2 ? "10" : y.ebitda,
    closing_cash: String([1200, 1300, 1400][i]),
    net_debt: String(1000 - ([1200, 1300, 1400][i] ?? 0)),
  }));
  return model;
}

function casesPanel(model: Model) {
  const payload = makePayload();
  payload.model = model;
  render(<SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<!doctype html>" />);
  fireEvent.click(screen.getByRole("button", { name: "Cases" }));
  return screen.getByRole("complementary", { name: /Scenarios/ });
}

const WORDS = { better: /\bbetter\b/g, worse: /\bworse\b/g } as const;
type Word = keyof typeof WORDS;
const count = (text: string, word: Word) => text.match(WORDS[word])?.length ?? 0;
/** The panel's text with a space at every element boundary, so a word ending one element keeps its word boundary. */
function spacedText(root: Node): string {
  return [...root.childNodes]
    .map((node) =>
      node.nodeType === Node.TEXT_NODE
        ? (node.textContent ?? "")
        : node instanceof Element
          ? ` ${spacedText(node)} `
          : "",
    )
    .join("");
}
const barsOf = (panel: HTMLElement) => [...panel.querySelectorAll('[data-tornado-bar="true"]')];
const GREEN = "bg-pastel-green-ink";
const RED = "bg-pastel-red-ink";
const wordOf = (bar: Element | undefined): Word | null =>
  bar?.classList.contains(GREEN) ? "better" : bar?.classList.contains(RED) ? "worse" : null;

/** A bar sits in the track div, which sits in its tornado row. */
const rowOfBar = (bar: Element): Element => {
  const found = bar.parentElement?.parentElement;
  if (!found) throw new Error("tornado bar is outside a tornado row");
  return found;
};

/** The row's printed "left · right" values, split at the separator between the two sides. */
function sidesOf(tornadoRow: Element): { left: string; right: string } {
  const header = tornadoRow.firstElementChild;
  if (!header) throw new Error("tornado row has no header");
  const text = header.textContent;
  const cut = text.lastIndexOf("·");
  if (cut < 0) throw new Error(`tornado row prints no two-sided value: ${text}`);
  return { left: text.slice(0, cut), right: text.slice(cut + 1) };
}

/** A side's text carries exactly the word its bar's colour calls for, and the other word not at all. */
function expectSideWord(side: string, bar: Element | undefined) {
  const expected = wordOf(bar);
  for (const word of ["better", "worse"] as const) {
    expect(count(side, word)).toBe(word === expected ? 1 : 0);
  }
}

beforeEach(() => {
  window.location.hash = "#model";
  // jsdom does not implement pointer capture.
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
});

afterEach(() => {
  cleanup();
  window.location.hash = "";
});

describe("M8 tornado better/worse words follow the drawn bar colour", () => {
  it("M8 a directional metric prints better after each green side and worse after each red side, and nowhere else", () => {
    const panel = casesPanel(directionalModel());
    const bars = barsOf(panel);
    const green = bars.filter((bar) => bar.classList.contains(GREEN));
    const red = bars.filter((bar) => bar.classList.contains(RED));
    expect(green.length).toBeGreaterThan(0);
    expect(red.length).toBeGreaterThan(0);
    for (const tornadoRow of new Set(bars.map(rowOfBar))) {
      const inRow = bars.filter((bar) => rowOfBar(bar) === tornadoRow);
      // The left bar grows from the centre to the left (style right: 50%), the right bar to the right.
      const leftBar = inRow.find((bar) => bar.getAttribute("style")?.includes("right: 50%"));
      const rightBar = inRow.find((bar) => bar.getAttribute("style")?.includes("left: 50%"));
      const { left, right } = sidesOf(tornadoRow);
      expectSideWord(left, leftBar);
      expectSideWord(right, rightBar);
    }
    expect(count(spacedText(panel), "better")).toBe(green.length);
    expect(count(spacedText(panel), "worse")).toBe(red.length);
  });

  it("M8 a non-directional metric (Min cash) prints neither word", () => {
    const panel = casesPanel(directionalModel());
    fireEvent.click(within(panel).getByRole("button", { name: "Min cash" }));
    expect(barsOf(panel).length).toBeGreaterThan(0);
    expect(`${panel.textContent} ${spacedText(panel)}`).not.toMatch(/\bbetter\b|\bworse\b/);
  });

  it("M8 a directional x metric with a negative base or value draws neutral bars and prints neither word", () => {
    const panel = casesPanel(negativeMultipleModel());
    const bars = barsOf(panel);
    expect(bars.length).toBeGreaterThan(0);
    for (const bar of bars) {
      expect(bar).not.toHaveClass(GREEN);
      expect(bar).not.toHaveClass(RED);
    }
    // A side with no bar prints a dash, and no word.
    expect(panel).toHaveTextContent("–");
    expect(`${panel.textContent} ${spacedText(panel)}`).not.toMatch(/\bbetter\b|\bworse\b/);
  });

  it(
    "B07-F10 suppresses sliver bars and better/worse words when a side rounds to the same text as Base",
    () => {
      const model = directionalModel();
      const rev = [100, 100, 100];
      const ebitda = [1000, 1000, 1000];
      const debt = [2604, 2604, 2604];
      const cash = [100, 100, 100];
      const netDebt = [2504, 2504, 2504];
      const capex = [4, 4, 4];
      const cfo = [4, 4, 4];
      const fcf = [0, 0, 0];
      model.sections = [
        {
          id: "Income statement",
          title: "Income statement",
          rows: [
            row("r-rev", "Revenue", figures(rev, rev)),
            row("r-ebitda", "Adj. EBITDA", figures(ebitda, ebitda)),
          ],
        },
        {
          id: "Cash flow",
          title: "Cash flow",
          rows: [
            row("r-int", "Cash interest", INTEREST),
            row(
              "r-tax",
              "Cash taxes and working capital, combined",
              figures([0, 0, 0], [0, 0, 0]),
            ),
            row("r-cfo", "CFO", figures(cfo, cfo)),
            row("r-capex", "Capex and intangibles", figures(capex, capex)),
            row("r-fcf", "FCF", figures(fcf, fcf)),
          ],
        },
        {
          id: "Balance sheet",
          title: "Balance sheet",
          rows: [
            row("r-cash", "Cash", figures(cash, cash)),
            row("r-debt", "Total debt", figures(debt, debt)),
            row("r-nd", "Net debt", figures(netDebt, netDebt)),
          ],
        },
        {
          id: "cm",
          title: "Credit metrics",
          rows: [
            row("r-ltm-eb", "LTM Adj. EBITDA", figures(ebitda, ebitda), { editable: false }),
            row(
              "r-nl",
              "Net leverage",
              figures([2.504, 2.504, 2.504], [4.5, 4.5, 4.5]),
              { editable: false, formatKind: "multiple" },
              multiple,
            ),
            row(
              "r-ic",
              "Interest cover",
              figures([16.67, 16.67, 16.67], [3.0, 3.0, 3.0]),
              { editable: false, formatKind: "multiple" },
              multiple,
            ),
          ],
        },
      ];
      const engine = model.forecastEngine;
      engine.anchor_revenue = "100";
      engine.anchor_closing_debt = "2604";
      engine.anchor_closing_cash = "100";
      engine.base_years = engine.base_years.map((y, i) => ({
        ...y,
        revenue: String(rev[i]),
        ebitda: String(ebitda[i]),
        tax_wc: "0",
        cfo: String(cfo[i]),
        capex: String(capex[i]),
        fcf: String(fcf[i]),
        closing_cash: String(cash[i]),
        closing_debt: String(debt[i]),
        net_debt: String(netDebt[i]),
      }));

      const panel = casesPanel(model);
      expect(within(panel).getByText("Base 2.50x")).toBeVisible();
      const capexRow = within(panel)
        .getByText(/^Capex % rev/, { selector: "span" })
        .closest("div")?.parentElement;
      if (!capexRow) throw new Error("Capex % rev row not found");
      // Left side is 2.501 -> rounds to 2.50x (same as Base): no bar, no "better".
      // Right side is 2.507 -> rounds to 2.51x (differs from Base): red bar, "worse".
      const { left, right } = sidesOf(capexRow);
      expect(left).toContain("2.50x");
      expect(left).not.toMatch(/\bbetter\b|\bworse\b/);
      expect(right).toContain("2.51x");
      expect(right).toMatch(/\bworse\b/);
      const rowBars = capexRow.querySelectorAll('[data-tornado-bar="true"]');
      expect(rowBars).toHaveLength(1);
      expect(rowBars[0]?.getAttribute("style")).toContain("left: 50%");
      expect(rowBars[0]).toHaveClass(RED);
    },
  );
});
