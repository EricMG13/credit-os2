// AK-8 for the Model engine. The expected figures are hand-worked from the forward model's year
// rule (revenue compounds, margin and shares are of revenue, interest is on opening debt), never
// read back from the engine under test.
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import type {
  CaseAssumptions,
  ForecastEngineSpec,
  ForecastYearBaseline,
  ModelAssumptionsState,
  ModelCell,
  ModelPeriod,
  ModelRow,
  SnapshotPayload,
} from "../types";
import {
  clearYearDriverDelta,
  clampDriverDelta,
  columnLetter,
  copyBaseToDownside,
  countCaseChanges,
  countModelChanges,
  DEFAULT_CASE_ASSUMPTIONS,
  DEFAULT_MODEL_ASSUMPTIONS,
  DRIVER_BOUNDS,
  DRIVER_IDS,
  evaluateModel,
  findModelRow,
  getAffectedCellKeys,
  getCellFormula,
  materializeCase,
  parseTsvPaste,
  readCaseMatrix,
  resetAllDriverDelta,
  setAllDriverDelta,
  setYearDriverDelta,
  splitTaxSupplied,
  type EvaluatedCell,
  type EvaluatedModel,
  type LeverageChartPoint,
} from "./modelEngine";

type Basis = ForecastEngineSpec["ebitda_basis"];
type Model = SnapshotPayload["model"];
type Case = "base" | "downside";

interface Options {
  sign?: 1 | -1;
  basis?: Basis;
  sparse?: boolean;
}

const YEARS = [0, 1, 2] as const;
const PERIODS: readonly ModelPeriod[] = [
  period("Q1", "quarterly", null),
  period("FY2024", "historic", null),
  period("FY2025", "historic", null),
  period("LTM", "ltm", null),
  period("PF", "pf", null),
  ...YEARS.map((i) => period(`B${String(i + 1)}`, "base", i)),
  ...YEARS.map((i) => period(`D${String(i + 1)}`, "downside", i)),
];

function period(id: string, group: ModelPeriod["group"], yearIndex: number | null): ModelPeriod {
  return { id, label: id, compactLabel: id, group, endDate: null, yearIndex };
}

interface Figures {
  revenue: number;
  ebitda: number;
  interest: number;
  tax: number;
  cfo: number;
  capex: number;
  fcf: number;
  debt: number;
  cash: number;
  undrawn: number;
}

// Base: growth 10%, margin 20%, interest 6% of opening debt, tax 5% and capex 4% of revenue.
const BASE: readonly Figures[] = [
  figures(1100, 220, 60, 55, 105, 44, 61, 161),
  figures(1210, 242, 60, 60.5, 121.5, 48.4, 73.1, 234.1),
  figures(1331, 266.2, 60, 66.55, 139.65, 53.24, 86.41, 320.51),
];
const DOWNSIDE: readonly Figures[] = [
  figures(1000, 180, 60, 50, 70, 40, 30, 130),
  figures(1000, 180, 60, 50, 70, 40, 30, 160),
  figures(1000, 180, 60, 50, 70, 40, 30, 190),
];
const ACTUAL = figures(1000, 200, 60, 50, 90, 40, 50, 100);

function figures(
  revenue: number,
  ebitda: number,
  interest: number,
  tax: number,
  cfo: number,
  capex: number,
  fcf: number,
  cash: number,
): Figures {
  return { revenue, ebitda, interest, tax, cfo, capex, fcf, debt: 1000, cash, undrawn: 100 };
}

function figuresFor(periodId: string): Figures {
  const list = periodId.startsWith("B") ? BASE : DOWNSIDE;
  const year = /^[BD](\d)$/.exec(periodId);
  return year === null ? ACTUAL : (list[Number(year[1]) - 1] ?? ACTUAL);
}

const SPARSE_GAPS = new Set(["ebitda", "interest", "cfo", "capex", "fcf"]);

type Pick = (f: Figures, sign: 1 | -1) => number | null;
interface RowDef {
  section: string;
  label: string;
  kind: ModelRow["formatKind"];
  pick: Pick;
  account?: string;
}

const IS = "Income statement";
const CF = "Cash flow";
const BS = "Balance sheet";
const CM = "Credit metrics";

function ebitdaRows(basis: Basis): RowDef[] {
  const on =
    (wanted: Basis): Pick =>
    (f) =>
      basis === wanted ? f.ebitda : null;
  const adj: Pick = (f) => (basis === "structuring_ebitda" ? null : f.ebitda);
  const adjRatio =
    (ratio: (f: Figures) => number): Pick =>
    (f) =>
      basis === "structuring_ebitda" ? null : ratio(f);
  const structRatio =
    (ratio: (f: Figures) => number): Pick =>
    (f) =>
      basis === "structuring_ebitda" ? ratio(f) : null;
  const total = (f: Figures) => f.debt / f.ebitda;
  const net = (f: Figures) => (f.debt - f.cash) / f.ebitda;
  const cover = (f: Figures) => f.ebitda / f.interest;
  return [
    { section: IS, label: "EBITDA", kind: "money", pick: on("reported_ebitda") },
    { section: IS, label: "Adj. EBITDA", kind: "money", pick: adj, account: "ebitda" },
    { section: CF, label: "Adj. EBITDA", kind: "money", pick: adj, account: "ebitda" },
    {
      section: IS,
      label: "Adj. EBITDA margin",
      kind: "percent",
      pick: adjRatio((f) => f.ebitda / f.revenue),
    },
    { section: IS, label: "Structuring EBITDA", kind: "money", pick: on("structuring_ebitda") },
    { section: CM, label: "LTM Adj. EBITDA", kind: "money", pick: adj },
    { section: CM, label: "Total leverage", kind: "multiple", pick: adjRatio(total) },
    { section: CM, label: "Net leverage", kind: "multiple", pick: adjRatio(net) },
    { section: CM, label: "Interest cover", kind: "multiple", pick: adjRatio(cover) },
    { section: CM, label: "LTM Structuring EBITDA", kind: "money", pick: on("structuring_ebitda") },
    {
      section: CM,
      label: "Total leverage on Structuring EBITDA",
      kind: "multiple",
      pick: structRatio(total),
    },
    {
      section: CM,
      label: "Net leverage on Structuring EBITDA",
      kind: "multiple",
      pick: structRatio(net),
    },
    {
      section: CM,
      label: "Interest cover on Structuring EBITDA",
      kind: "multiple",
      pick: structRatio(cover),
    },
  ];
}

function rowDefs(basis: Basis): RowDef[] {
  const money = (section: string, label: string, pick: Pick, account?: string): RowDef => ({
    section,
    label,
    kind: "money",
    pick,
    ...(account === undefined ? {} : { account }),
  });
  return [
    money(IS, "Revenue", (f) => f.revenue, "revenue"),
    { section: IS, label: "Revenue YoY", kind: "percent", pick: (f) => f.revenue / 1000 - 1 },
    ...ebitdaRows(basis),
    money(CF, "Cash interest", (f, s) => s * f.interest, "interest"),
    money(CF, "Cash taxes and working capital, combined", (f, s) => s * f.tax, "tax"),
    money(CF, "CFO", (f) => f.cfo, "cfo"),
    money(CF, "Capex and intangibles", (f, s) => s * f.capex, "capex"),
    money(CF, "FCF", (f) => f.fcf, "fcf"),
    money(CF, "Acquisitions", () => null),
    money(CF, "Debt issued (repaid)", () => 0),
    money(CF, "Dividends", () => null),
    money(CF, "Net cash flow", (f) => f.fcf),
    money(BS, "Cash", (f) => f.cash),
    money(BS, "Undrawn revolver", (f) => f.undrawn),
    money(BS, "Liquidity", (f) => f.cash + f.undrawn),
    money(BS, "Total debt", (f) => f.debt),
    money(BS, "Net debt", (f) => f.debt - f.cash),
    { section: CM, label: "FCF to debt", kind: "percent", pick: (f) => f.fcf / f.debt },
    { section: CM, label: "Capex to revenue", kind: "percent", pick: (f) => f.capex / f.revenue },
  ];
}

const rowId = (section: string, label: string): string => `${section}|${label}`;
const key = (section: string, label: string, periodId: string): string =>
  `${rowId(section, label)}:${periodId}`;

function buildCell(def: RowDef, periodId: string, options: Required<Options>): ModelCell {
  const forecast = /^[BD]\d$/.test(periodId);
  const onEarnings = /leverage|cover|LTM .*EBITDA|EBITDA margin/.test(def.label);
  const blank = options.sparse && forecast && (onEarnings || SPARSE_GAPS.has(def.account ?? ""));
  const value = blank ? null : def.pick(figuresFor(periodId), options.sign);
  return value === null
    ? { value: null, display: "–", traceId: null, reason: "not in handoff" }
    : {
        value: value.toFixed(6),
        display: `as written ${value.toFixed(6)}`,
        traceId: `t-${def.label}-${periodId}`,
        reason: null,
      };
}

function baseline(periodId: string, options: Required<Options>): ForecastYearBaseline {
  const f = figuresFor(periodId);
  const text = (account: string, value: number) =>
    options.sparse && SPARSE_GAPS.has(account) ? null : String(value);
  return {
    period_id: periodId,
    revenue: text("revenue", f.revenue),
    ebitda: text("ebitda", f.ebitda),
    interest: text("interest", options.sign * f.interest),
    tax_wc: text("tax", options.sign * f.tax),
    cfo: text("cfo", f.cfo),
    capex: text("capex", options.sign * f.capex),
    fcf: text("fcf", f.fcf),
    closing_debt: String(f.debt),
    closing_cash: String(f.cash),
    undrawn: String(f.undrawn),
    liquidity: String(f.cash + f.undrawn),
    net_debt: String(f.debt - f.cash),
    drivers: {},
  };
}

function buildModel(input: Options = {}): Model {
  const options = { sign: 1, basis: "adj_ebitda", sparse: false, ...input } as Required<Options>;
  const sections = [IS, CF, BS, CM].map((title) => ({
    id: title,
    title,
    rows: rowDefs(options.basis)
      .filter((def) => def.section === title)
      .map((def) => ({
        id: rowId(def.section, def.label),
        label: def.label,
        display: def.label,
        style: "plain",
        groupParentId: null,
        editable: true,
        formatKind: def.kind,
        unit: null,
        cells: Object.fromEntries(PERIODS.map((p) => [p.id, buildCell(def, p.id, options)])),
      })),
  }));
  const s = options.sign;
  return {
    unit: "USD millions",
    periods: PERIODS,
    sections,
    forecastEngine: {
      ebitda_basis: options.basis,
      downside_mode: "drivers",
      outflow_signs: { interest: s, capex: s, tax_wc: s, dividends: s, acquisitions: s },
      anchor_period_id: "LTM",
      anchor_revenue: "1000",
      anchor_closing_debt: "1000",
      anchor_closing_cash: "100",
      anchor_undrawn: "100",
      base_years: ["B1", "B2", "B3"].map((id) => baseline(id, options)),
      downside_years: ["D1", "D2", "D3"].map((id) => baseline(id, options)),
    },
  };
}

function kpi(display: string, modelRef: SnapshotPayload["kpis"]["liquidity"]["modelRef"]) {
  return { value: "1", display, unit: null, subline: ["as published"], modelRef, traceId: "k" };
}

const KPIS: SnapshotPayload["kpis"] = {
  creditScore: kpi("3", null),
  valuation: kpi("2", null),
  ltmAdjEbitda: kpi("$200m", {
    section: IS,
    rowId: rowId(IS, "Revenue"),
    primaryPeriodId: "LTM",
    comparePeriodIds: ["FY2025"],
    formatKind: "money",
  }),
  ltmNetLeverage: kpi("4.50x", {
    section: CM,
    rowId: rowId(CM, "Net leverage"),
    primaryPeriodId: "LTM",
    comparePeriodIds: [],
    formatKind: "multiple",
  }),
  ltmInterestCover: kpi("3.33x", null),
  liquidity: kpi("$261m", {
    section: BS,
    rowId: rowId(BS, "Liquidity"),
    primaryPeriodId: "B1",
    comparePeriodIds: ["LTM"],
    formatKind: "money",
  }),
};

function assume(
  side: Case,
  deltas: CaseAssumptions["deltas"],
  cashSweep = false,
): ModelAssumptionsState {
  return { ...DEFAULT_MODEL_ASSUMPTIONS, [side]: { deltas, cashSweep } };
}

function run(
  model: Model,
  assumptions: ModelAssumptionsState = DEFAULT_MODEL_ASSUMPTIONS,
  overrides: Record<string, number> = {},
): EvaluatedModel {
  return evaluateModel(model, KPIS, assumptions, overrides);
}

function cell(
  evaluated: EvaluatedModel,
  section: string,
  label: string,
  id: string,
): EvaluatedCell {
  const found = evaluated.cells[key(section, label, id)];
  if (found === undefined) throw new Error(`no cell ${key(section, label, id)}`);
  return found;
}

const num = (evaluated: EvaluatedModel, section: string, label: string, id: string) =>
  cell(evaluated, section, label, id).value;

function expectVerbatim(model: Model, evaluated: EvaluatedModel, only: (id: string) => boolean) {
  for (const section of model.sections) {
    for (const row of section.rows) {
      for (const [id, original] of Object.entries(row.cells)) {
        if (!only(id)) continue;
        const got = evaluated.cells[`${row.id}:${id}`];
        expect(got?.exactText, `${row.id}:${id}`).toBe(original.value);
        expect(got?.display, `${row.id}:${id}`).toBe(original.display);
        expect(got?.isScrubbed).toBe(false);
        expect(got?.isOverridden).toBe(false);
      }
    }
  }
}

describe("zero-delta baseline", () => {
  it("names the eleven drivers and default assumptions", () => {
    expect(DRIVER_IDS).toHaveLength(11);
    expect(new Set(DRIVER_IDS).size).toBe(11);
    expect(DEFAULT_CASE_ASSUMPTIONS).toEqual({ deltas: {}, cashSweep: false });
  });

  it.each([
    ["positive outflows", {}],
    ["negative outflows", { sign: -1 }],
    ["structuring basis", { basis: "structuring_ebitda" }],
    ["sparse forecast", { sparse: true }],
  ] as const)("reproduces every cell and KPI verbatim: %s", (_name, options) => {
    const model = buildModel(options);
    const zeros = Object.fromEntries(DRIVER_IDS.map((id) => [id, [0, 0, 0]]));
    for (const assumptions of [DEFAULT_MODEL_ASSUMPTIONS, assume("base", zeros)]) {
      const evaluated = run(model, assumptions);
      expectVerbatim(model, evaluated, () => true);
      expect(evaluated.hasAnyChanges).toBe(false);
      expect(evaluated.overrideCount).toBe(0);
      expect(evaluated.modifiedKpis.size).toBe(0);
      expect(evaluated.liveKpis).toEqual(KPIS);
    }
  });
});

describe("cascade and case isolation", () => {
  it("compounds Base revenue growth through to leverage and cover", () => {
    const model = buildModel();
    const out = run(model, assume("base", { revenueGrowthPp: [2, 2, 2] }));
    expect(num(out, IS, "Revenue", "B1")).toBeCloseTo(1120, 6);
    expect(num(out, IS, "Revenue", "B2")).toBeCloseTo(1254.4, 6);
    expect(num(out, IS, "Revenue", "B3")).toBeCloseTo(1404.928, 6);
    expect(num(out, IS, "Revenue YoY", "B1")).toBeCloseTo(0.12, 6);
    expect(num(out, IS, "Adj. EBITDA", "B1")).toBeCloseTo(224, 6);
    expect(num(out, CF, "Adj. EBITDA", "B1")).toBeCloseTo(224, 6);
    expect(num(out, CM, "LTM Adj. EBITDA", "B1")).toBeCloseTo(224, 6);
    expect(num(out, CF, "CFO", "B1")).toBeCloseTo(108, 6);
    expect(num(out, CF, "FCF", "B1")).toBeCloseTo(63.2, 6);
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(163.2, 6);
    expect(num(out, BS, "Net debt", "B1")).toBeCloseTo(836.8, 6);
    expect(num(out, BS, "Liquidity", "B1")).toBeCloseTo(263.2, 6);
    expect(num(out, CM, "Net leverage", "B1")).toBeCloseTo(836.8 / 224, 6);
    expect(num(out, CM, "Interest cover", "B1")).toBeCloseTo(224 / 60, 6);
    expect(num(out, CM, "FCF to debt", "B1")).toBeCloseTo(0.0632, 6);
    expect(cell(out, IS, "Revenue", "B1")).toMatchObject({
      display: "1,120.0",
      exactText: "1120.000000",
      isScrubbed: true,
      isOverridden: false,
    });
    expect(out.hasAnyChanges).toBe(true);
    expectVerbatim(model, out, (id) => !id.startsWith("B"));
  });

  it("scrubbing Downside leaves Base and history byte-identical", () => {
    const model = buildModel();
    const out = run(model, assume("downside", { ebitdaMarginPp: [-2, -2, -2] }));
    expect(num(out, IS, "Adj. EBITDA", "D1")).toBeCloseTo(160, 6);
    expectVerbatim(model, out, (id) => !id.startsWith("D"));
  });

  it("moves interest on the rate delta in the year scrubbed, and cash from then on", () => {
    const out = run(buildModel(), assume("base", { interestRateBps: [100] }));
    expect(num(out, CF, "Cash interest", "B1")).toBeCloseTo(70, 6);
    expect(num(out, CF, "Cash interest", "B2")).toBeCloseTo(60, 6);
    expect(num(out, CM, "Interest cover", "B1")).toBeCloseTo(220 / 70, 6);
    expect(num(out, BS, "Cash", "B3")).toBeCloseTo(310.51, 6);
  });

  it("applies capex, tax, distributions, acquisitions and repayment", () => {
    const out = run(
      buildModel(),
      assume("base", {
        capexPctRevenuePp: [1],
        taxWcPp: [1],
        distributions: [5],
        acquisitions: [7],
        debtRepayment: [100],
      }),
    );
    expect(num(out, CF, "Capex and intangibles", "B1")).toBeCloseTo(55, 6);
    expect(num(out, CF, "Cash taxes and working capital, combined", "B1")).toBeCloseTo(66, 6);
    expect(num(out, CF, "FCF", "B1")).toBeCloseTo(39, 6);
    expect(num(out, BS, "Total debt", "B1")).toBeCloseTo(900, 6);
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(27, 6);
    expect(num(out, CF, "Debt issued (repaid)", "B1")).toBeCloseTo(-100, 6);
    expect(num(out, CF, "Net cash flow", "B1")).toBeCloseTo(-73, 6);
    // Interest in year 2 is on the lower opening debt: 60 - 100 * 6%.
    expect(num(out, CF, "Cash interest", "B2")).toBeCloseTo(54, 6);
    // Accounts the run does not state are never fabricated.
    expect(cell(out, CF, "Dividends", "B1").display).toBe("–");
    expect(cell(out, CF, "Acquisitions", "B1").value).toBeNull();
  });
});

describe("absent accounts", () => {
  it("stay absent whatever the scrubbers do", () => {
    const out = run(
      buildModel({ sparse: true }),
      assume("base", {
        revenueGrowthPp: [2, 2, 2],
        ebitdaMarginPp: [1, 1, 1],
        capexPctRevenuePp: [1, 1, 1],
        interestRateBps: [100, 100, 100],
      }),
    );
    for (const [section, label] of [
      [IS, "Adj. EBITDA"],
      [CF, "Capex and intangibles"],
      [CF, "FCF"],
      [CF, "Cash interest"],
    ] as const) {
      expect(cell(out, section, label, "B2")).toMatchObject({ value: null, display: "–" });
    }
    expect(num(out, IS, "Revenue", "B1")).toBeCloseTo(1120, 6);
    // With no EBITDA, growth says nothing about cash: it is not moved by the cost side alone.
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(161, 6);
  });
});

describe("EBITDA basis (CS-R8)", () => {
  it("moves only the Structuring rows on a Structuring basis", () => {
    const model = buildModel({ basis: "structuring_ebitda" });
    const out = run(model, assume("base", { ebitdaMarginPp: [5] }));
    expect(out.ebitdaBasis).toBe("structuring_ebitda");
    expect(num(out, IS, "Structuring EBITDA", "B1")).toBeCloseTo(275, 6);
    expect(num(out, CM, "Net leverage on Structuring EBITDA", "B1")).toBeCloseTo(
      (1000 - 216) / 275,
      6,
    );
    expect(cell(out, IS, "Adj. EBITDA", "B1").display).toBe("–");
    expect(cell(out, CM, "Net leverage", "B1").value).toBeNull();
    const point = out.leverageSeries.find((p) => p.periodId === "B1");
    expect(point?.baseNetLeverage).toBeCloseTo(784 / 275, 6);
    expect(point?.ebitdaBasis).toBe("structuring_ebitda");
  });

  it("moves the reported row, and Adj. rows only where they are the same figure", () => {
    const out = run(
      buildModel({ basis: "reported_ebitda" }),
      assume("base", { ebitdaMarginPp: [5] }),
    );
    expect(num(out, IS, "EBITDA", "B1")).toBeCloseTo(275, 6);
    expect(num(out, IS, "Adj. EBITDA", "B1")).toBeCloseTo(275, 6);
  });

  it("builds a chronological series with history on both lines", () => {
    const series: readonly LeverageChartPoint[] = run(buildModel()).leverageSeries;
    expect(series.map((p) => p.periodId)).toEqual([
      "FY2024",
      "FY2025",
      "LTM",
      "PF",
      "B1",
      "B2",
      "B3",
    ]);
    expect(series[2]).toMatchObject({ baseNetLeverage: 4.5, downsideNetLeverage: 4.5 });
    expect(series[4]?.baseFcf).toBe(61);
    expect(series[4]?.downsideFcf).toBe(30);
  });
});

describe("signs and cash sweep", () => {
  const scrub = { revenueGrowthPp: [2, 2, 2], capexPctRevenuePp: [1, 1, 1] };

  it("gives the same leverage and FCF whichever sign the handoff writes outflows", () => {
    const plus = run(buildModel({ sign: 1 }), assume("base", scrub, true));
    const minus = run(buildModel({ sign: -1 }), assume("base", scrub, true));
    for (const id of ["B1", "B2", "B3"]) {
      for (const [section, label] of [
        [CF, "FCF"],
        [CM, "Net leverage"],
        [CM, "Interest cover"],
        [CM, "Capex to revenue"],
      ] as const) {
        expect(num(minus, section, label, id)).toBeCloseTo(num(plus, section, label, id) ?? NaN, 6);
      }
      const capex = num(plus, CF, "Capex and intangibles", id) ?? NaN;
      expect(num(minus, CF, "Capex and intangibles", id)).toBeCloseTo(-capex, 6);
    }
    expect(cell(minus, CF, "Capex and intangibles", "B1").display).toBe("(56.0)");
  });

  it.each([1, -1] as const)("sweeps excess cash into debt (sign %i)", (sign) => {
    const out = run(buildModel({ sign }), assume("base", {}, true));
    expect(num(out, BS, "Total debt", "B1")).toBeCloseTo(939, 6);
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(100, 6);
    expect(Math.abs(num(out, CF, "Cash interest", "B2") ?? NaN)).toBeCloseTo(56.34, 6);
    expect(num(out, BS, "Total debt", "B2")).toBeCloseTo(862.24, 6);
    expect(num(out, BS, "Cash", "B2")).toBeCloseTo(100, 6);
  });

  it("draws the revolver up to its capacity and no further", () => {
    const small = run(buildModel(), assume("base", { distributions: [200] }, true));
    expect(num(small, BS, "Total debt", "B1")).toBeCloseTo(1039, 6);
    expect(num(small, BS, "Cash", "B1")).toBeCloseTo(0, 6);
    expect(num(small, BS, "Undrawn revolver", "B1")).toBeCloseTo(61, 6);
    const large = run(buildModel(), assume("base", { distributions: [500] }, true));
    expect(num(large, BS, "Total debt", "B1")).toBeCloseTo(1100, 6);
    expect(num(large, BS, "Cash", "B1")).toBeCloseTo(-239, 6);
    expect(num(large, BS, "Undrawn revolver", "B1")).toBe(0);
  });

  it("restores revolver capacity when a later year repays the draw", () => {
    const out = run(buildModel(), assume("base", { distributions: [200] }, true));
    expect(num(out, BS, "Undrawn revolver", "B2")).toBeCloseTo(100, 6);
  });

  it("never repays more debt than there is", () => {
    const out = run(buildModel(), assume("base", { debtRepayment: [5000] }));
    expect(num(out, BS, "Total debt", "B1")).toBe(0);
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(-839, 6);
  });
});

describe("manual overrides", () => {
  it("cascades a forecast override to dependent figures", () => {
    const model = buildModel();
    const target = key(IS, "Revenue", "B1");
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [target]: 1200 });
    expect(cell(out, IS, "Revenue", "B1")).toMatchObject({ value: 1200, isOverridden: true });
    expect(num(out, IS, "Adj. EBITDA", "B1")).toBeCloseTo(240, 6);
    expect(num(out, IS, "Revenue", "B2")).toBeCloseTo(1320, 6);
    expect(num(out, CM, "Total leverage", "B1")).toBeCloseTo(1000 / 240, 6);
    expect(out.overrideCount).toBe(1);
    expectVerbatim(model, out, (id) => !id.startsWith("B"));
    expect(getCellFormula(model, out, rowId(IS, "Revenue"), "B1")).toMatchObject({
      expression: "Manual override",
      kind: "override",
      isManualOverride: true,
    });
  });

  it.each([
    ["Cash interest", CF, 80, CM, "Interest cover", 220 / 80],
    ["CFO", CF, 205, BS, "Cash", 261],
    ["FCF", CF, 161, BS, "Cash", 261],
    ["Capex and intangibles", CF, 54, CF, "FCF", 51],
    ["Dividends", CF, 11, BS, "Cash", 150],
    ["Acquisitions", CF, 11, BS, "Cash", 150],
    ["Debt issued (repaid)", CF, -61, BS, "Total debt", 939],
    ["Total debt", BS, 880, CM, "Total leverage", 4],
    ["Cash", BS, 120, BS, "Net debt", 880],
    ["Undrawn revolver", BS, 50, BS, "Liquidity", 211],
  ] as const)("override of %s flows to %s", (label, section, value, toSection, to, expected) => {
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(section, label, "B1")]: value,
    });
    expect(num(out, toSection, to, "B1")).toBeCloseTo(expected, 6);
  });

  it("applies an override on a ratio or a history cell and recomputes that column only", () => {
    const model = buildModel();
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Adj. EBITDA", "LTM")]: 250,
      [key(CM, "Interest cover", "B1")]: 9,
    });
    expect(num(out, CM, "LTM Adj. EBITDA", "LTM")).toBe(250);
    expect(num(out, CM, "Net leverage", "LTM")).toBeCloseTo(3.6, 6);
    expect(num(out, CM, "Interest cover", "B1")).toBe(9);
    expectVerbatim(model, out, (id) => id !== "LTM" && id !== "B1");
    expect(out.liveKpis.ltmNetLeverage).toMatchObject({ display: "3.60x", value: "3.600000" });
  });

  it("fills a gap only from the analyst's own figure", () => {
    const model = buildModel({ sparse: true });
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(IS, "Adj. EBITDA", "B1")]: 250 });
    expect(num(out, IS, "Adj. EBITDA", "B1")).toBe(250);
    expect(num(out, CM, "Total leverage", "B1")).toBeCloseTo(4, 6);
    expect(cell(out, CM, "Total leverage", "B2").value).toBeNull();
  });

  it("reads a zero denominator as a gap with its reason", () => {
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Adj. EBITDA", "B1")]: 0,
    });
    expect(cell(out, CM, "Net leverage", "B1")).toMatchObject({ value: null, display: "–" });
    expect(cell(out, CM, "Net leverage", "B1").reason).toMatch(/zero or negative/);
  });

  it("rejects a figure that is not finite, and ignores keys with no cell", () => {
    for (const bad of [NaN, Infinity]) {
      expect(() =>
        run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, { [key(IS, "Revenue", "B1")]: bad }),
      ).toThrow(RangeError);
    }
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, { "nothing:B1": 1 });
    expect(out.overrideCount).toBe(0);
    expect(out.hasAnyChanges).toBe(false);
  });

  it("rejects a scrubber delta that is not finite", () => {
    expect(() => run(buildModel(), assume("base", { revenueGrowthPp: [NaN] }))).toThrow(RangeError);
  });
});

describe("KPIs", () => {
  it("follows the Model cell a tile points to", () => {
    const out = run(buildModel(), assume("base", { revenueGrowthPp: [2] }));
    expect(out.liveKpis.liquidity).toMatchObject({
      value: "263.200000",
      display: "$263m",
      subline: ["LTM as written 200.000000"],
    });
    expect(out.modifiedKpis.has("liquidity")).toBe(true);
    expect(out.modifiedKpis.has("ltmAdjEbitda")).toBe(false);
    expect(out.modifiedKpis.has("creditScore")).toBe(false);
    expect(out.liveKpis.ltmAdjEbitda).toBe(KPIS.ltmAdjEbitda);
  });
});

describe("Formula Bar", () => {
  it("letters columns as a spreadsheet does", () => {
    expect([0, 25, 26, 51, 52, 701, 702].map(columnLetter)).toEqual([
      "A",
      "Z",
      "AA",
      "AZ",
      "BA",
      "ZZ",
      "AAA",
    ]);
  });

  it("names the operands of a recomputed figure by their coordinates", () => {
    const model = buildModel();
    const out = run(model, assume("base", { revenueGrowthPp: [2] }));
    const formula = getCellFormula(model, out, rowId(CM, "Net leverage"), "B1");
    const debt = getCellFormula(model, out, rowId(BS, "Net debt"), "B1");
    const ebitda = getCellFormula(model, out, rowId(CM, "LTM Adj. EBITDA"), "B1");
    expect(formula.kind).toBe("formula");
    expect(formula.expression).toBe(`= Net debt (${debt.ref}) / LTM Adj. EBITDA (${ebitda.ref})`);
    // Columns: A labels, then Q1, FY2024, FY2025, LTM, PF, B1.
    expect(getCellFormula(model, out, rowId(IS, "Revenue"), "B1").ref).toBe("G3");
  });

  it("describes every forecast flow once scrubbed", () => {
    const model = buildModel();
    const out = run(
      model,
      assume("base", { revenueGrowthPp: [2], interestRateBps: [50], debtRepayment: [10] }),
    );
    for (const [section, label, id] of [
      [IS, "Revenue", "B1"],
      [IS, "Adj. EBITDA", "B1"],
      [CF, "Cash interest", "B1"],
      [CF, "CFO", "B1"],
      [CF, "Capex and intangibles", "B1"],
      [CF, "FCF", "B1"],
      [BS, "Cash", "B1"],
      [BS, "Total debt", "B1"],
    ] as const) {
      const got = getCellFormula(model, out, rowId(section, label), id);
      expect(got.kind, label).toBe("formula");
      expect(got.expression, label).toMatch(/^= /);
    }
  });

  it("gives lineage for an untouched figure and a reason for a gap", () => {
    const model = buildModel();
    const out = run(model);
    expect(getCellFormula(model, out, rowId(IS, "Revenue"), "LTM")).toMatchObject({
      kind: "baseline",
      traceId: "t-Revenue-LTM",
      isManualOverride: false,
    });
    expect(getCellFormula(model, out, rowId(CF, "Dividends"), "B1")).toMatchObject({
      kind: "gap",
      expression: "not in handoff",
    });
    expect(getCellFormula(model, out, "no-such-row", "B1").kind).toBe("gap");
  });
});

describe("affected cells", () => {
  it("lights up a driver's cascade from the year dragged to the horizon", () => {
    const keys = getAffectedCellKeys(buildModel(), "revenueGrowthPp", "base", 1);
    for (const [section, label] of [
      [IS, "Revenue"],
      [IS, "Revenue YoY"],
      [IS, "Adj. EBITDA"],
      [CF, "CFO"],
      [CF, "FCF"],
      [BS, "Cash"],
      [BS, "Net debt"],
      [CM, "Net leverage"],
      [CM, "Interest cover"],
    ] as const) {
      expect(keys.has(key(section, label, "B2")), label).toBe(true);
      expect(keys.has(key(section, label, "B3")), label).toBe(true);
      expect(keys.has(key(section, label, "B1")), label).toBe(false);
    }
    expect([...keys].some((k) => k.endsWith(":D2"))).toBe(false);
  });

  it("covers every driver and skips cells with no figure", () => {
    const model = buildModel();
    for (const driver of DRIVER_IDS) {
      const keys = getAffectedCellKeys(model, driver, "downside", "all");
      expect(keys.size, driver).toBeGreaterThan(0);
      expect([...keys].every((k) => /:D\d$/.test(k))).toBe(true);
      expect(keys.has(key(CF, "Dividends", "D1"))).toBe(false);
    }
  });
});

describe("parseTsvPaste", () => {
  it("parses spreadsheet tokens and never returns NaN", () => {
    expect(parseTsvPaste("1,234.5\t(42.0)\n12.5%\t4.25x\t–\tbad")).toEqual([
      [1234.5, -42],
      [0.125, 4.25, null, null],
    ]);
    expect(parseTsvPaste("$10\t£2.5\t€-3\t-$4\t-\t\t+7\t.5\r\n")).toEqual([
      [10, 2.5, -3, -4, null, null, 7, 0.5],
    ]);
    expect(parseTsvPaste("1,23\t(-1)\tInfinity\t1e3\t(5")).toEqual([
      [null, null, null, null, null],
    ]);
    expect(parseTsvPaste("9".repeat(400))).toEqual([[null]]);
    expect(parseTsvPaste("")).toEqual([]);
  });
});

const delta = fc.oneof(fc.constant(0), fc.double({ min: -1000, max: 1000, noNaN: true }));
const caseArbitrary = fc.record({
  deltas: fc.dictionary(fc.constantFrom(...DRIVER_IDS), fc.array(delta, { maxLength: 3 })),
  cashSweep: fc.boolean(),
});
const optionArbitrary = fc.record({
  sign: fc.constantFrom(1 as const, -1 as const),
  basis: fc.constantFrom<Basis>("adj_ebitda", "structuring_ebitda", "reported_ebitda"),
  sparse: fc.boolean(),
});

describe("properties", () => {
  it("never produces NaN or an infinity, and keeps debt and revolver non-negative", () => {
    fc.assert(
      fc.property(optionArbitrary, caseArbitrary, caseArbitrary, (options, base, downside) => {
        const out = run(buildModel(options), { base, downside });
        for (const [cellKey, got] of Object.entries(out.cells)) {
          expect(got.value === null || Number.isFinite(got.value), cellKey).toBe(true);
          expect(got.display).not.toMatch(/NaN|Infinity/);
          if (/Total debt:|Undrawn revolver:/.test(cellKey)) {
            expect(got.value ?? 0, cellKey).toBeGreaterThanOrEqual(-1e-6);
          }
        }
      }),
    );
  });

  it("scrubbing Base never mutates a non-Base cell", () => {
    fc.assert(
      fc.property(optionArbitrary, caseArbitrary, (options, base) => {
        const model = buildModel(options);
        const out = run(model, { ...DEFAULT_MODEL_ASSUMPTIONS, base });
        expectVerbatim(model, out, (id) => !id.startsWith("B"));
      }),
    );
  });

  it("returns to the exact baseline when every delta goes back to zero", () => {
    fc.assert(
      fc.property(optionArbitrary, caseArbitrary, (options, base) => {
        const model = buildModel(options);
        run(model, { base, downside: base });
        const zeroed = {
          deltas: Object.fromEntries(Object.keys(base.deltas).map((id) => [id, [0, 0, 0]])),
          cashSweep: false,
        };
        const out = run(model, { base: zeroed, downside: zeroed });
        expectVerbatim(model, out, () => true);
      }),
    );
  });
});

function withCell(model: Model, label: string, id: string, value: string | null): Model {
  const written: ModelCell = { value, display: value ?? "–", traceId: null, reason: null };
  return {
    ...model,
    sections: model.sections.map((section) => ({
      ...section,
      rows: section.rows.map((row) =>
        row.label === label ? { ...row, cells: { ...row.cells, [id]: written } } : row,
      ),
    })),
  };
}

function withBaseYears(model: Model, patch: Partial<ForecastYearBaseline>): Model {
  const spec = model.forecastEngine;
  const base_years = spec.base_years.map((year) => ({ ...year, ...patch }));
  return { ...model, forecastEngine: { ...spec, base_years } };
}

describe("edge cases", () => {
  // A reported basis whose Adj. EBITDA is a different figure from reported.
  const differing = () =>
    withCell(buildModel({ basis: "reported_ebitda" }), "Adj. EBITDA", "B1", "300");

  it("never feeds a Structuring memo figure into reported EBITDA", () => {
    const model = withCell(differing(), "LTM Structuring EBITDA", "B1", "300");
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, {
      [key(CM, "LTM Structuring EBITDA", "B1")]: 999,
    });
    expect(num(out, IS, "EBITDA", "B1")).toBe(220);
    expect(num(out, BS, "Cash", "B1")).toBe(161);
  });

  it("highlights no Adj. EBITDA row a reported basis cannot move", () => {
    const keys = getAffectedCellKeys(differing(), "ebitdaMarginPp", "base", 0);
    expect(keys.has(key(IS, "EBITDA", "B1"))).toBe(true);
    for (const [section, label] of [
      [IS, "Adj. EBITDA"],
      [CM, "LTM Adj. EBITDA"],
      [CM, "Total leverage"],
      [CM, "Interest cover"],
    ] as const) {
      expect(keys.has(key(section, label, "B1")), label).toBe(false);
    }
  });

  it("says a figure is missing when a summed row cannot be worked", () => {
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(BS, "Cash", "B1")]: -1e308,
      [key(BS, "Total debt", "B1")]: 1e308,
    });
    expect(cell(out, BS, "Net debt", "B1")).toMatchObject({
      value: null,
      reason: "A figure is missing or out of range.",
    });
  });

  it.each(["closing_debt", "undrawn"] as const)(
    "leaves a negative baseline %s alone at zero delta",
    (field) => {
      const model = withBaseYears(buildModel(), { [field]: "-5" });
      const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(CM, "Net leverage", "B1")]: 1 });
      expect(num(out, BS, "Total debt", "B1")).toBe(1000);
      expect(num(out, BS, "Undrawn revolver", "B1")).toBe(100);
    },
  );

  it("takes growth on an entered prior year where the run had none", () => {
    const model = withBaseYears(withCell(buildModel(), "Revenue", "B1", null), { revenue: null });
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(IS, "Revenue", "B1")]: 1200 });
    expect(num(out, IS, "Revenue YoY", "B2")).toBeCloseTo(1210 / 1200 - 1, 6);
  });
});

// --- Fix round 1 -----------------------------------------------------------------------------

// The shape the real projection sends: every forecast year writes its outflows with one sign, while
// `outflow_signs` is -1 because a historical column printed a negative figure.
function realShape(sign: 1 | -1): Model {
  const written: Readonly<Record<string, number>> = {
    revenue: 1100,
    ebitda: 220,
    interest: sign * 60,
    tax_wc: sign * 30,
    cfo: 130,
    capex: sign * 44,
    fcf: 86,
  };
  const rows: readonly [string, string, string][] = [
    [IS, "Revenue", "revenue"],
    [IS, "Adj. EBITDA", "ebitda"],
    [CF, "Cash interest", "interest"],
    [CF, "Cash taxes and working capital, combined", "tax_wc"],
    [CF, "CFO", "cfo"],
    [CF, "Capex and intangibles", "capex"],
    [CF, "FCF", "fcf"],
  ];
  let model = buildModel();
  for (const [section, label, account] of rows) {
    for (const id of ["B1", "B2", "B3"]) {
      model = withRow(model, section, label, id, String(written[account]));
    }
  }
  const texts = Object.fromEntries(Object.entries(written).map(([k, v]) => [k, String(v)]));
  const spec = withBaseYears(model, texts).forecastEngine;
  const outflow_signs = { interest: -1, capex: -1, tax_wc: -1 } as const;
  return { ...model, forecastEngine: { ...spec, outflow_signs } };
}

// One written figure in one column, adding the row where the fixture has none.
function withRow(
  model: Model,
  section: string,
  label: string,
  id: string,
  value: string | null,
): Model {
  const written: ModelCell = { value, display: value ?? "–", traceId: null, reason: null };
  return {
    ...model,
    sections: model.sections.map((s) => {
      if (s.title !== section) return s;
      const found = s.rows.find((row) => row.label === label);
      const row: ModelRow = found ?? {
        id: rowId(section, label),
        label,
        display: label,
        style: "plain",
        groupParentId: null,
        editable: true,
        formatKind: "multiple",
        unit: null,
        cells: {},
      };
      const next = { ...row, cells: { ...row.cells, [id]: written } };
      return {
        ...s,
        rows: found ? s.rows.map((r) => (r === found ? next : r)) : [...s.rows, next],
      };
    }),
  };
}

const TAXES = "Cash taxes and working capital, combined";
const CAPEX = "Capex and intangibles";

it.each([undefined, "33"])("reconciles split tax and WC with combined amount %s", (tax_wc) => {
  // 1,100 revenue grows by 10 to 1,110. Cash tax rises from 55 to 66.60
  // (6% of 1,110), and the WC inflow falls from 22 to 16.65 (-1.5% of 1,110).
  // EBITDA rises by 2, so CFO falls by 14.95 and FCF by 24.95 with 10 more Capex.
  let model = withBaseYears(realShape(1), {
    tax_wc,
    cash_tax: "55",
    working_capital: "-22",
    cfo: "127",
    fcf: "83",
    drivers: { cash_tax_pct_revenue: "0.05", working_capital_pct_revenue: "-0.02" },
  });
  model = withRow(model, CF, "Cash taxes", "B1", "55");
  model = withRow(model, CF, "Change in working capital", "B1", "-22");
  if (tax_wc !== undefined) model = withRow(model, CF, TAXES, "B1", tax_wc);
  model = withRow(model, CF, "CFO", "B1", "127");
  model = withRow(model, CF, "FCF", "B1", "83");
  const adjusted = assume("base", {
    revenueGrowthPp: [1],
    cashTaxPct: [1],
    workingCapitalPct: [0.5],
    capexAmount: [10],
  });
  const out = run(model, { ...adjusted, base: { ...adjusted.base, capexMode: "absolute" } });
  expect(cell(out, CF, "Cash taxes", "B1").exactText).toBe("66.600000");
  expect(cell(out, CF, "Change in working capital", "B1").exactText).toBe("-16.650000");
  expect(cell(out, CF, "CFO", "B1").exactText).toBe("112.050000");
  expect(cell(out, CF, "FCF", "B1").exactText).toBe("58.050000");
  expect(cell(out, CF, CAPEX, "B1").exactText).toBe("54.000000");
});

it("keeps the unsplit residual when the payload supplies only cash tax", () => {
  let model = withBaseYears(realShape(1), {
    tax_wc: "30",
    cash_tax: "55",
    drivers: { cash_tax_pct_revenue: "0.05" },
  });
  model = withRow(model, CF, "Cash taxes", "B1", "55");
  // At 1,110 revenue, cash tax rises by 11.60 and the residual falls by 25 / 110.
  const out = run(model, assume("base", { revenueGrowthPp: [1], cashTaxPct: [1] }));
  expect(num(out, CF, "CFO", "B1")).toBeCloseTo(120.6272727273, 9);
});

it("leaves working capital missing and unavailable to scrub when only a zero share is supplied", () => {
  const model = withBaseYears(withRow(realShape(1), CF, "Change in working capital", "B1", null), {
    working_capital: null,
    drivers: { working_capital_pct_revenue: "0.00" },
  });
  expect(
    model.forecastEngine.base_years.map((year) => splitTaxSupplied(year, "workingCapitalPct")),
  ).toEqual([false, false, false]);
  const out = run(model, assume("base", { workingCapitalPct: [1] }));
  expect(num(out, CF, "Change in working capital", "B1")).toBeNull();
  expect(num(out, CF, "CFO", "B1")).toBe(130);
  expect(num(out, CF, "FCF", "B1")).toBe(86);
});

it.each([
  ["30", 120],
  [null, 130],
] as const)(
  "gives the combined tax override precedence over split drivers with baseline %s",
  (tax_wc, cfo) => {
    let model = withBaseYears(realShape(1), { tax_wc, cash_tax: "20", working_capital: "10" });
    model = withRow(model, CF, "Cash taxes", "B1", "20");
    model = withRow(model, CF, "Change in working capital", "B1", "10");
    const out = run(model, assume("base", { cashTaxPct: [1], workingCapitalPct: [1] }), {
      [key(CF, TAXES, "B1")]: 40,
    });
    expect(num(out, CF, TAXES, "B1")).toBe(40);
    expect(num(out, CF, "Cash taxes", "B1")).toBe(20);
    expect(num(out, CF, "Change in working capital", "B1")).toBe(10);
    expect(num(out, CF, "CFO", "B1")).toBe(cfo);
  },
);

it("uses the supplied split outflow signs when the baseline amounts are zero", () => {
  let model = withBaseYears(realShape(1), {
    cash_tax: "0.00",
    working_capital: "0.00",
    tax_wc: "0",
  });
  model = withRow(model, CF, "Cash taxes", "B1", "0.00");
  model = withRow(model, CF, "Change in working capital", "B1", "0.00");
  model = withRow(model, CF, TAXES, "B1", "0");
  const spec = model.forecastEngine;
  model.forecastEngine = {
    ...spec,
    outflow_signs: { ...spec.outflow_signs, cash_tax: -1, working_capital: -1 },
  };
  const out = run(model, assume("base", { cashTaxPct: [1], workingCapitalPct: [2] }));
  expect(num(out, CF, "Cash taxes", "B1")).toBe(-11);
  expect(num(out, CF, "Change in working capital", "B1")).toBe(-22);
  expect(num(out, CF, "CFO", "B1")).toBe(97);
});

it("infers positive=outflow for a zero split WC year from a nonzero sibling", () => {
  const wc = "Change in working capital";
  let model = withRow(withRow(realShape(1), CF, wc, "B1", "0.00"), CF, wc, "B2", "-22");
  const spec = model.forecastEngine;
  const base_years = spec.base_years.map((y) => ({
    ...y,
    working_capital: y.period_id === "B2" ? "-22" : "0.00",
  }));
  const outflow_signs = { ...spec.outflow_signs, working_capital: -1 as const };
  model = { ...model, forecastEngine: { ...spec, outflow_signs, base_years } };
  const scrubbed = run(model, assume("base", { workingCapitalPct: [1] }));
  const entered = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(CF, wc, "B1")]: 11 });
  for (const out of [scrubbed, entered]) {
    const got = [num(out, CF, wc, "B1"), num(out, CF, TAXES, "B1"), num(out, CF, "CFO", "B1")];
    expect(got).toEqual([11, 41, 119]);
  }
});

it("preserves a tax and working capital inflow and reduces it after a share increase", () => {
  // Year 1 has revenue 1,100, EBITDA 220, interest 60, and capex 44.
  const written = { tax_wc: "-20", cfo: "180", fcf: "136" };
  let model = realShape(1);
  model = withRow(model, CF, TAXES, "B1", written.tax_wc);
  model = withRow(model, CF, "CFO", "B1", written.cfo);
  model = withRow(model, CF, "FCF", "B1", written.fcf);
  const spec = model.forecastEngine;
  const base_years = spec.base_years.map((year) =>
    year.period_id === "B1" ? { ...year, ...written } : year,
  );
  model = { ...model, forecastEngine: { ...spec, base_years } };
  const cashFlows = (out: EvaluatedModel) =>
    [TAXES, "CFO", "FCF"].map((label) => num(out, CF, label, "B1"));
  expect(cashFlows(run(model, DEFAULT_MODEL_ASSUMPTIONS))).toEqual([-20, 180, 136]);
  expect(cashFlows(run(model, assume("base", { taxWcPp: [1] })))).toEqual([-9, 169, 125]);
});

it("preserves the tax and working capital inflow when every forecast year is negative", () => {
  const written = { tax_wc: "-20", cfo: "180", fcf: "136" };
  const years = ["B1", "B2", "B3"];
  let model = withBaseYears(realShape(1), written);
  for (const id of years) {
    model = withRow(model, CF, TAXES, id, written.tax_wc);
    model = withRow(model, CF, "CFO", id, written.cfo);
    model = withRow(model, CF, "FCF", id, written.fcf);
  }
  const baseline = run(model, DEFAULT_MODEL_ASSUMPTIONS);
  const adjusted = run(model, assume("base", { taxWcPp: [1, 1, 1] }));
  for (const id of years) {
    const cashFlows = (out: EvaluatedModel) =>
      [TAXES, "CFO", "FCF"].map((label) => num(out, CF, label, id));
    expect(cashFlows(baseline)).toEqual([-20, 180, 136]);
    expect(cashFlows(adjusted)).toEqual([-9, 169, 125]);
  }
});

describe.each([1, -1] as const)("forecast outflow sign %i under mixed history", (sign) => {
  const shown = (out: EvaluatedModel, label: string, id = "B1") => num(out, CF, label, id);

  it("raises capex and lowers FCF on a capex share increase", () => {
    const out = run(realShape(sign), assume("base", { capexPctRevenuePp: [1] }));
    expect(shown(out, CAPEX)).toBeCloseTo(sign * 55, 6);
    expect(num(out, CM, "Capex to revenue", "B1")).toBeCloseTo(0.05, 6);
    expect(shown(out, "FCF")).toBeCloseTo(75, 6);
  });

  it("takes the higher capex and taxes of higher growth out of cash", () => {
    const out = run(realShape(sign), assume("base", { revenueGrowthPp: [10] }));
    expect(shown(out, TAXES)).toBeCloseTo((sign * 30 * 1200) / 1100, 6);
    expect(shown(out, "CFO")).toBeCloseTo(130 + 20 - 30 / 11, 6);
    expect(shown(out, "FCF")).toBeCloseTo(130 + 20 - 30 / 11 - 48, 6);
  });

  it("raises tax and working capital paid on a share increase", () => {
    const out = run(realShape(sign), assume("base", { taxWcPp: [1] }));
    expect(shown(out, TAXES)).toBeCloseTo(sign * 41, 6);
    expect(shown(out, "CFO")).toBeCloseTo(119, 6);
  });

  it("lowers FCF on a higher capex override", () => {
    const override = { [key(CF, CAPEX, "B1")]: sign * 54 };
    const out = run(realShape(sign), DEFAULT_MODEL_ASSUMPTIONS, override);
    expect(shown(out, "FCF")).toBeCloseTo(76, 6);
  });

  it("raises interest and lowers cover and cash flow on a rate increase", () => {
    const out = run(realShape(sign), assume("base", { interestRateBps: [100] }));
    expect(shown(out, "Cash interest")).toBeCloseTo(sign * 70, 6);
    expect(num(out, CM, "Interest cover", "B1")).toBeCloseTo(220 / 70, 6);
    expect(shown(out, "CFO")).toBeCloseTo(120, 6);
    expect(shown(out, "FCF")).toBeCloseTo(76, 6);
  });

  it("raises next year's CFO when debt is repaid", () => {
    const out = run(realShape(sign), assume("base", { debtRepayment: [200] }));
    expect(shown(out, "Cash interest", "B2")).toBeCloseTo(sign * 48, 6);
    expect(shown(out, "CFO", "B2")).toBeCloseTo(142, 6);
  });
});

describe("forecast outflow sign fallbacks", () => {
  it("reads a zero year's sign from the case's other years", () => {
    const [first, ...rest] = realShape(1).forecastEngine.base_years;
    const spec = realShape(1).forecastEngine;
    const base_years = [{ ...(first as ForecastYearBaseline), capex: "0" }, ...rest];
    const model = { ...realShape(1), forecastEngine: { ...spec, base_years } };
    const out = run(model, assume("base", { capexPctRevenuePp: [1] }));
    expect(num(out, CF, CAPEX, "B1")).toBeCloseTo(55, 6);
    expect(num(out, CF, "FCF", "B1")).toBeCloseTo(75, 6);
  });
});

describe("cash sweep floors", () => {
  it("never sweeps recovering cash back to an earlier shortfall", () => {
    const model = withBaseYears(buildModel(), { undrawn: null });
    const out = run(model, assume("base", { ebitdaMarginPp: [-20] }, true));
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(-59, 6);
    expect(num(out, BS, "Cash", "B2")).toBeCloseTo(0, 6);
    expect(num(out, BS, "Cash", "B3")).toBeCloseTo(0, 6);
  });

  it("sweeps only positive cash when opening cash is negative", () => {
    const model = buildModel();
    const forecastEngine = { ...model.forecastEngine, anchor_closing_cash: "-50" };
    const out = run({ ...model, forecastEngine }, assume("base", { distributions: [150] }, true));
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(0, 6);
    expect(num(out, BS, "Total debt", "B1")).toBeCloseTo(989, 6);
    expect(num(out, BS, "Undrawn revolver", "B1")).toBeCloseTo(100, 6);
  });
});

describe("cash sweep and the revolver", () => {
  const shortfall = assume("base", { distributions: [200] }, true);

  it("never restores more than the year's facility", () => {
    const model = buildModel();
    const spec = model.forecastEngine;
    const base_years = spec.base_years.map((year, i) =>
      i === 0 ? year : { ...year, undrawn: "10" },
    );
    const out = run({ ...model, forecastEngine: { ...spec, base_years } }, shortfall);
    expect(num(out, BS, "Undrawn revolver", "B2")).toBeCloseTo(100, 6);
    expect(out.cells[key(BS, "Undrawn revolver", "B2")]?.isScrubbed).toBe(false);
  });

  it("draws nothing against an entered debt issuance", () => {
    const out = run(buildModel(), assume("base", { distributions: [500] }, true), {
      [key(CF, "Debt issued (repaid)", "B1")]: 0,
    });
    expect(num(out, BS, "Total debt", "B1")).toBe(1000);
    expect(num(out, BS, "Undrawn revolver", "B1")).toBe(100);
  });

  it("keeps debt and cash consistent with an entered undrawn revolver", () => {
    const out = run(buildModel(), shortfall, { [key(BS, "Undrawn revolver", "B1")]: 100 });
    expect(num(out, BS, "Total debt", "B1")).toBe(1000);
    expect(num(out, BS, "Cash", "B1")).toBeCloseTo(-39, 6);
  });
});

describe("invalidated operands", () => {
  it("leaves no stale sum or ratio when cash overflows", () => {
    const out = run(
      buildModel(),
      assume("base", { distributions: [1e308], acquisitions: [1e308] }),
    );
    for (const [section, label] of [
      [BS, "Cash"],
      [BS, "Net debt"],
      [BS, "Liquidity"],
      [CM, "Net leverage"],
    ] as const) {
      expect(cell(out, section, label, "B1"), label).toMatchObject({ value: null, display: "–" });
    }
  });
});

describe("negative zero", () => {
  it("never leaves the engine", () => {
    const model = withCell(buildModel(), "Dividends", "B1", "-0.0");
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(IS, "Revenue", "B1")]: -0 });
    expect(Object.is(num(out, CF, "Dividends", "B1"), 0)).toBe(true);
    expect(Object.is(num(out, IS, "Revenue", "B1"), 0)).toBe(true);
    for (const got of parseTsvPaste("(0.0)\t-0\t-0%\t(0)")[0] ?? []) {
      expect(Object.is(got, 0)).toBe(true);
    }
  });
});

describe("negative KPI tiles", () => {
  const card = KPIS.liquidity;

  it.each([
    ["($200m)", 250, "$250m", "money"],
    ["-$200m", 250, "$250m", "money"],
    ["$261m", -250, "($250m)", "money"],
    ["$261m", -0.001, "$0m", "money"],
    ["4.50x", -0.001, "0.00x", "multiple"],
  ] as const)("redraws %s at %d as %s", (published, value, expected, formatKind) => {
    const modelRef = card.modelRef === null ? null : { ...card.modelRef, formatKind };
    const kpis = { ...KPIS, liquidity: { ...card, display: published, modelRef } };
    const out = evaluateModel(buildModel(), kpis, DEFAULT_MODEL_ASSUMPTIONS, {
      [key(BS, "Liquidity", "B1")]: value,
    });
    expect(out.liveKpis.liquidity.display).toBe(expected);
  });
});

describe("robustness", () => {
  it("takes an undefined delta list as no change", () => {
    const base = { deltas: { revenueGrowthPp: undefined }, cashSweep: false };
    const out = run(buildModel(), { base, downside: DEFAULT_CASE_ASSUMPTIONS });
    expect(out.hasAnyChanges).toBe(false);
  });

  it("works YoY from the prior column where the run's growth was -100%", () => {
    const model = withCell(withCell(buildModel(), "Revenue", "B2", "0"), "Revenue YoY", "B2", "-1");
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, { [key(IS, "Revenue", "B2")]: 550 });
    expect(num(out, IS, "Revenue YoY", "B2")).toBeCloseTo(-0.5, 6);
  });

  it("returns no column or reference for an unknown column", () => {
    const model = buildModel();
    expect(columnLetter(-1)).toBe("");
    expect(getCellFormula(model, run(model), rowId(IS, "Revenue"), "nope").ref).toBe("");
  });

  it("rejects a delta that is not finite past the last year", () => {
    const bad = assume("downside", { acquisitions: [0, 0, 0, NaN] });
    expect(() => run(buildModel(), bad)).toThrow(RangeError);
    const model = buildModel();
    const forecastEngine = { ...model.forecastEngine, base_years: [], downside_years: [] };
    expect(() => run({ ...model, forecastEngine }, bad)).toThrow(RangeError);
  });

  it("reads a currency amount with a percent or multiple suffix as unreadable", () => {
    expect(parseTsvPaste("$10%\t€4x\t-£2%\t($3x)")).toEqual([[null, null, null, null]]);
  });

  it("shows a figure too large to write out as a gap", () => {
    const target = key(IS, "Revenue", "B1");
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, { [target]: 1.5e21 });
    expect(cell(out, IS, "Revenue", "B1")).toMatchObject({
      value: null,
      exactText: null,
      display: "–",
      reason: "The figure is out of range.",
    });
    const margin = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Adj. EBITDA margin", "B1")]: 1e20,
    });
    expect(cell(margin, IS, "Adj. EBITDA margin", "B1").display).toBe("–");
  });
});

describe("leverage memo rows", () => {
  it.each([
    ["adj_ebitda", "Total-debt Multiple"],
    ["structuring_ebitda", "Total-debt Structuring multiple"],
  ] as const)("follow total debt on the LTM column only (%s)", (basis, label) => {
    const model = withRow(buildModel({ basis }), CM, label, "LTM", "5.000000");
    const out = run(withCell(model, label, "B1", null), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(BS, "Total debt", "LTM")]: 800,
      [key(BS, "Total debt", "B1")]: 800,
    });
    expect(num(out, CM, label, "LTM")).toBeCloseTo(4, 6);
    expect(num(out, CM, label, "B1")).toBeNull();
  });
});

describe("affected cells precision", () => {
  const secured = (basis: Basis) =>
    withRow(buildModel({ basis }), CM, "Senior secured leverage", "B1", "2");

  it("highlights secured leverage only where Adj. EBITDA moves", () => {
    const secure = key(CM, "Senior secured leverage", "B1");
    const on = (basis: Basis) =>
      getAffectedCellKeys(secured(basis), "ebitdaMarginPp", "base", 0).has(secure);
    expect(on("adj_ebitda")).toBe(true);
    expect(on("structuring_ebitda")).toBe(false);
  });

  it("lights interest and cash flow only after the repayment year", () => {
    for (const scope of [0, "all"] as const) {
      const keys = getAffectedCellKeys(buildModel(), "debtRepayment", "base", scope);
      expect(keys.has(key(BS, "Total debt", "B1"))).toBe(true);
      expect(keys.has(key(CM, "Total leverage", "B1"))).toBe(true);
      for (const [section, label] of [
        [CF, "Cash interest"],
        [CF, "CFO"],
        [CF, "FCF"],
        [CM, "Interest cover"],
      ] as const) {
        expect(keys.has(key(section, label, "B1")), label).toBe(false);
        expect(keys.has(key(section, label, "B2")), label).toBe(true);
        expect(keys.has(key(section, label, "B3")), label).toBe(true);
      }
    }
  });

  it("lights nothing for a negative year", () => {
    expect(getAffectedCellKeys(buildModel(), "revenueGrowthPp", "base", -1).size).toBe(0);
  });
});

describe("C-L1: anchor period overrides cascade into forecast", () => {
  it("starts Y1 carry from overridden anchor Revenue, Total debt, and Cash while keeping baseline anchor diffs", () => {
    const revOut = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "LTM")]: 1200,
    });
    expect(num(revOut, IS, "Revenue", "B1")).toBeCloseTo(1320, 6);
    expect(num(revOut, IS, "Revenue", "B2")).toBeCloseTo(1452, 6);
    expect(num(revOut, IS, "Adj. EBITDA", "B1")).toBeCloseTo(264, 6);
    expect(num(revOut, IS, "Revenue", "D1")).toBeCloseTo(1200, 6);
    expect(num(revOut, IS, "Revenue", "FY2025")).toBe(1000);

    const debtOut = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(BS, "Total debt", "LTM")]: 800,
    });
    expect(num(debtOut, CF, "Cash interest", "B1")).toBeCloseTo(48, 6);
    expect(num(debtOut, BS, "Total debt", "B1")).toBeCloseTo(800, 6);
    expect(num(debtOut, CF, "Cash interest", "B2")).toBeCloseTo(48, 6);

    const cashOut = run(buildModel(), assume("base", {}, true), {
      [key(BS, "Cash", "LTM")]: 250,
    });
    expect(num(cashOut, BS, "Cash", "B1")).toBeCloseTo(250, 6);
    expect(num(cashOut, BS, "Total debt", "B1")).toBeCloseTo(939, 6);
  });

  it("matches the last historic/LTM/PF anchor period when anchor_period_id is null", () => {
    const model = buildModel();
    model.forecastEngine = { ...model.forecastEngine, anchor_period_id: null };
    const out = run(model, DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "PF")]: 1200,
    });
    expect(num(out, IS, "Revenue", "B1")).toBeCloseTo(1320, 6);
    expect(num(out, IS, "Revenue YoY", "B1")).toBeCloseTo(0.1, 6);
    expect(cell(out, IS, "Revenue YoY", "B1").isScrubbed).toBe(false);
    expect(num(out, IS, "Revenue YoY", "D1")).toBeCloseTo(0, 6);
    expect(cell(out, IS, "Revenue YoY", "D1").isScrubbed).toBe(false);
  });

  it("keeps Y1 Revenue YoY intact on anchor override and compounds growth changes", () => {
    const baseOut = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "LTM")]: 1200,
    });
    expect(num(baseOut, IS, "Revenue YoY", "B1")).toBeCloseTo(0.1, 6);
    expect(cell(baseOut, IS, "Revenue YoY", "B1").isScrubbed).toBe(false);
    expect(num(baseOut, IS, "Revenue YoY", "D1")).toBeCloseTo(0, 6);
    expect(cell(baseOut, IS, "Revenue YoY", "D1").isScrubbed).toBe(false);

    const grownOut = run(buildModel(), assume("base", { revenueGrowthPp: [2] }), {
      [key(IS, "Revenue", "LTM")]: 1200,
    });
    expect(num(grownOut, IS, "Revenue", "B1")).toBeCloseTo(1344, 6);
    expect(num(grownOut, IS, "Revenue YoY", "B1")).toBeCloseTo(0.12, 6);

    const fyModel = buildModel();
    fyModel.forecastEngine = { ...fyModel.forecastEngine, anchor_period_id: "FY2025" };
    const fyOut = run(fyModel, DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "FY2025")]: 1200,
    });
    expect(num(fyOut, IS, "Revenue", "B1")).toBeCloseTo(1320, 6);
    expect(num(fyOut, IS, "Revenue YoY", "B1")).toBeCloseTo(0.1, 6);
    expect(cell(fyOut, IS, "Revenue YoY", "B1").isScrubbed).toBe(false);
    expect(num(fyOut, IS, "Revenue YoY", "D1")).toBeCloseTo(0, 6);
    expect(cell(fyOut, IS, "Revenue YoY", "D1").isScrubbed).toBe(false);
  });

  it("marks Y1 Revenue YoY as a gap when anchor Revenue is overridden to 0", () => {
    const out = run(buildModel(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "LTM")]: 0,
    });
    expect(cell(out, IS, "Revenue YoY", "B1")).toMatchObject({
      value: null,
      display: "–",
      reason: "The prior-year figure is not positive.",
    });
  });

  it("updates Y1 Adj. EBITDA YoY from anchor Adj. EBITDA and Revenue overrides", () => {
    const withAdjYoy = (): Model => {
      const withB1 = withRow(buildModel(), IS, "Adj. EBITDA YoY", "B1", "0.1");
      const withD1 = withRow(withB1, IS, "Adj. EBITDA YoY", "D1", "-0.1");
      return {
        ...withD1,
        sections: withD1.sections.map((s) => ({
          ...s,
          rows: s.rows.map((r) =>
            r.label === "Adj. EBITDA YoY" ? { ...r, formatKind: "percent" } : r,
          ),
        })),
      };
    };

    const ebitdaOnly = run(withAdjYoy(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Adj. EBITDA", "LTM")]: 250,
    });
    expect(num(ebitdaOnly, IS, "Adj. EBITDA YoY", "B1")).toBeCloseTo(-0.12, 6);
    expect(num(ebitdaOnly, IS, "Adj. EBITDA YoY", "D1")).toBeCloseTo(-0.28, 6);

    const both = run(withAdjYoy(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "LTM")]: 1200,
      [key(IS, "Adj. EBITDA", "LTM")]: 240,
    });
    expect(num(both, IS, "Adj. EBITDA YoY", "B1")).toBeCloseTo(0.1, 6);

    const revOnly = run(withAdjYoy(), DEFAULT_MODEL_ASSUMPTIONS, {
      [key(IS, "Revenue", "LTM")]: 1200,
    });
    expect(num(revOnly, IS, "Adj. EBITDA YoY", "B1")).toBeCloseTo(0.32, 6);
  });
});

describe("G-L4: chartColumns label pairing and handoff-only forecast fallback", () => {
  it("pairs Base and Downside by normalized period label rather than array index", () => {
    const model = buildModel();
    const rename = (id: string, label: string, compact: string): ModelPeriod => ({
      id,
      label,
      compactLabel: compact,
      group: id.startsWith("B") ? "base" : "downside",
      endDate: null,
      yearIndex: null,
    });
    model.periods = [
      ...model.periods.filter((p) => p.group !== "base" && p.group !== "downside"),
      rename("B1", "Base FY2026", "FY26E"),
      rename("B2", "Base FY2027", "FY27E"),
      rename("D2", "Downside FY2027", "FY27D"),
    ];
    model.forecastEngine = {
      ...model.forecastEngine,
      base_years: model.forecastEngine.base_years.slice(0, 2),
      downside_years: model.forecastEngine.downside_years.slice(1, 2),
    };
    const out = run(model);
    const fy26 = out.leverageSeries.find((p) => p.periodId === "B1");
    const fy27 = out.leverageSeries.find((p) => p.periodId === "B2");
    expect(fy26?.downsideNetLeverage).toBeNull();
    expect(fy27?.downsideNetLeverage).toBeCloseTo((1000 - 160) / 180, 6);
  });

  it("includes handoff-only base and downside periods when forecastEngine.base_years is empty", () => {
    const model = buildModel();
    model.periods = [
      ...model.periods.filter((p) => p.group !== "base" && p.group !== "downside"),
      {
        id: "B1",
        label: "Base FY2026",
        compactLabel: "FY26E",
        group: "base",
        endDate: null,
        yearIndex: 1,
      },
      {
        id: "D1",
        label: "Downside FY2026",
        compactLabel: "FY26D",
        group: "downside",
        endDate: null,
        yearIndex: 1,
      },
      {
        id: "D2",
        label: "Downside FY2027",
        compactLabel: "FY27D",
        group: "downside",
        endDate: null,
        yearIndex: 2,
      },
    ];
    model.forecastEngine = {
      ...model.forecastEngine,
      base_years: [],
      downside_years: [],
    };
    const out = run(model);
    const fy26 = out.leverageSeries.find((p) => p.periodId === "B1");
    const fy27 = out.leverageSeries.find((p) => p.periodId === "D2");
    expect(fy26?.baseNetLeverage).toBeCloseTo((1000 - 161) / 220, 6);
    expect(fy26?.downsideNetLeverage).toBeCloseTo((1000 - 130) / 180, 6);
    expect(fy27?.baseNetLeverage).toBeNull();
    expect(fy27?.downsideNetLeverage).toBeCloseTo((1000 - 160) / 180, 6);
  });
});

describe("M1 driver bounds, matrix helpers & canonical sparsity", () => {
  it("exposes exact DRIVER_BOUNDS and clamps, rounds to 4dp, and normalizes -0", () => {
    expect(Object.keys(DRIVER_BOUNDS)).toEqual([...DRIVER_IDS]);
    expect(DRIVER_BOUNDS.revenueGrowthPp).toEqual({ min: -25, max: 25, step: 0.5 });
    expect(DRIVER_BOUNDS.interestRateBps).toEqual({ min: -300, max: 500, step: 25 });
    expect(DRIVER_BOUNDS.debtRepayment).toEqual({ min: -1000, max: 1000, step: 10 });

    expect(clampDriverDelta("revenueGrowthPp", 40)).toBe(25);
    expect(clampDriverDelta("revenueGrowthPp", -40)).toBe(-25);
    expect(clampDriverDelta("ebitdaMarginPp", 1.23456)).toBe(1.2346);
    expect(Object.is(clampDriverDelta("revenueGrowthPp", -0), 0)).toBe(true);
    expect(Object.is(clampDriverDelta("revenueGrowthPp", -0.00001), 0)).toBe(true);
    expect(() => clampDriverDelta("revenueGrowthPp", Number.NaN)).toThrow(RangeError);
    expect(() => clampDriverDelta("revenueGrowthPp", Number.POSITIVE_INFINITY)).toThrow(RangeError);
  });

  it("handles All broadcast, per-year pinning, clear, and phantom 0-pin pruning canonically", () => {
    const s1 = setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 2.5, 3);
    expect(s1.deltas.revenueGrowthPp).toEqual([2.5, 2.5, 2.5]);
    expect(s1.allDeltas).toEqual({ revenueGrowthPp: 2.5 });
    expect(s1.yearOverrides).toBeUndefined();
    expect(countCaseChanges(s1, 3)).toBe(1);

    const s2 = setYearDriverDelta(s1, "revenueGrowthPp", 1, 4, 3);
    expect(s2.deltas.revenueGrowthPp).toEqual([2.5, 4, 2.5]);
    expect(s2.allDeltas).toEqual({ revenueGrowthPp: 2.5 });
    expect(s2.yearOverrides).toEqual({ revenueGrowthPp: { 1: 4 } });
    expect(countCaseChanges(s2, 3)).toBe(2);

    const s3 = clearYearDriverDelta(s2, "revenueGrowthPp", 1, 3);
    expect(s3.deltas.revenueGrowthPp).toEqual([2.5, 2.5, 2.5]);
    expect(s3.yearOverrides).toBeUndefined();
    expect(countCaseChanges(s3, 3)).toBe(1);

    // Pinning 0 while All === 2.5 is meaningful; resetting All prunes the phantom 0-pin.
    const pinnedZero = setYearDriverDelta(s1, "revenueGrowthPp", 0, 0, 3);
    expect(pinnedZero.deltas.revenueGrowthPp).toEqual([0, 2.5, 2.5]);
    expect(pinnedZero.yearOverrides).toEqual({ revenueGrowthPp: { 0: 0 } });
    expect(countCaseChanges(pinnedZero, 3)).toBe(2);

    const reset = resetAllDriverDelta(pinnedZero, "revenueGrowthPp", 3);
    expect(reset).toEqual(DEFAULT_CASE_ASSUMPTIONS);
    expect("allDeltas" in reset).toBe(false);
    expect("yearOverrides" in reset).toBe(false);
    expect(countCaseChanges(reset, 3)).toBe(0);

    // Pinning 0 when All is 0 produces canonical DEFAULT_CASE_ASSUMPTIONS directly.
    expect(setYearDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 0, 0, 3)).toEqual(
      DEFAULT_CASE_ASSUMPTIONS,
    );
  });

  it("never promotes a short legacy array to All and filters out-of-range pins", () => {
    const legacyShort: CaseAssumptions = {
      deltas: { revenueGrowthPp: [2.5, 2.5] },
      cashSweep: false,
    };
    expect(readCaseMatrix(legacyShort, 3)).toEqual({
      all: {},
      years: { revenueGrowthPp: { 0: 2.5, 1: 2.5 } },
    });
    expect(countCaseChanges(legacyShort, 3)).toBe(2);

    const legacyUniform: CaseAssumptions = {
      deltas: { revenueGrowthPp: [2.5, 2.5, 2.5] },
      cashSweep: false,
    };
    expect(readCaseMatrix(legacyUniform, 3)).toEqual({
      all: { revenueGrowthPp: 2.5 },
      years: {},
    });
    expect(countCaseChanges(legacyUniform, 3)).toBe(1);

    const outOfRange = materializeCase(
      { revenueGrowthPp: 0 },
      { revenueGrowthPp: { 0: 0, 1: 2, 4: 9 } },
      false,
      3,
    );
    expect(outOfRange).toEqual({
      deltas: { revenueGrowthPp: [0, 2, 0] },
      yearOverrides: { revenueGrowthPp: { 1: 2 } },
      cashSweep: false,
    });
  });

  it("copies Base to Downside respecting target yearCount and counts model changes", () => {
    let base = setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 2, 3);
    base = setYearDriverDelta(base, "revenueGrowthPp", 2, 5, 3);
    base = { ...base, cashSweep: true };

    const down = copyBaseToDownside(base, 3, 2);
    expect(down).toEqual({
      deltas: { revenueGrowthPp: [2, 2] },
      allDeltas: { revenueGrowthPp: 2 },
      cashSweep: true,
    });
    expect(countModelChanges({ base, downside: down }, 3, 2)).toBe(3 + 2);
    const extra = setAllDriverDelta({ ...base, capexMode: "absolute" }, "cashTaxPct", 1, 3);
    expect(
      copyBaseToDownside(extra, 3, 2, (d) => d !== "cashTaxPct" && d !== "capexAmount"),
    ).toEqual(down);
  });

  it("finds model rows by section title and row label", () => {
    const model = buildModel();
    expect(findModelRow(model, "Credit metrics", "Net leverage")?.id).toBe(
      "Credit metrics|Net leverage",
    );
    expect(findModelRow(model, "Credit metrics", "Missing row")).toBeUndefined();
  });
});
