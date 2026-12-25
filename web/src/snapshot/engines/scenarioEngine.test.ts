import { describe, expect, it } from "vitest";
import type {
  CaseAssumptions,
  ForecastEngineSpec,
  ForecastYearBaseline,
  ModelCell,
  ModelPeriod,
  ModelRow,
  SnapshotPayload,
} from "../types";
import {
  cellKey,
  DEFAULT_CASE_ASSUMPTIONS,
  DEFAULT_MODEL_ASSUMPTIONS,
  setAllDriverDelta,
  setYearDriverDelta,
} from "./modelEngine";
import {
  applyPresetToCase,
  BEST_CASE_DELTAS,
  BEST_CASE_DISCLOSURE,
  buildScenarioLens,
  buildTornadoRead,
  SCENARIO_METRICS,
  SCENARIO_PRESETS,
  type ScenarioCaseOutcome,
  type ScenarioPresetId,
  type TornadoIntensity,
  type TornadoResult,
} from "./scenarioEngine";

type Model = SnapshotPayload["model"];
type Basis = ForecastEngineSpec["ebitda_basis"];

const period = (
  id: string,
  group: ModelPeriod["group"],
  label = id,
  compactLabel = id,
  endDate: string | null = null,
  yearIndex: number | null = null,
): ModelPeriod => ({
  id,
  label,
  compactLabel,
  group,
  endDate,
  yearIndex,
});

const cell = (value: string | null): ModelCell => ({
  value,
  display: value ?? "–",
  traceId: value === null ? null : "t.profile",
  reason: value === null ? "not in handoff" : null,
});

interface YearInput {
  id: string;
  revenue: number;
  ebitda: number | null;
  interest: number | null;
  tax: number | null;
  cfo: number | null;
  capex: number | null;
  fcf: number | null;
  debt: number | null;
  cash: number | null;
}

function makeYear(y: YearInput): ForecastYearBaseline {
  return {
    period_id: y.id,
    revenue: String(y.revenue),
    ebitda: y.ebitda === null ? null : String(y.ebitda),
    interest: y.interest === null ? null : String(y.interest),
    tax_wc: y.tax === null ? null : String(y.tax),
    cfo: y.cfo === null ? null : String(y.cfo),
    capex: y.capex === null ? null : String(y.capex),
    fcf: y.fcf === null ? null : String(y.fcf),
    closing_debt: y.debt === null ? null : String(y.debt),
    closing_cash: y.cash === null ? null : String(y.cash),
    undrawn: "100",
    liquidity: y.cash === null ? null : String(y.cash + 100),
    net_debt: y.debt === null || y.cash === null ? null : String(y.debt - y.cash),
    drivers: {},
  };
}

function makeModel(options?: {
  basis?: Basis;
  baseYears?: YearInput[];
  downYears?: YearInput[];
  omitCashRow?: boolean;
  anchorDebt?: string | null;
  endDates?: boolean;
}): Model {
  const basis = options?.basis ?? "adj_ebitda";
  const baseYears = options?.baseYears ?? [
    {
      id: "B1",
      revenue: 1100,
      ebitda: 220,
      interest: 60,
      tax: 55,
      cfo: 105,
      capex: 44,
      fcf: 61,
      debt: 1000,
      cash: 161,
    },
    {
      id: "B2",
      revenue: 1210,
      ebitda: 242,
      interest: 60,
      tax: 60.5,
      cfo: 121.5,
      capex: 48.4,
      fcf: 73.1,
      debt: 1000,
      cash: 234.1,
    },
    {
      id: "B3",
      revenue: 1331,
      ebitda: 266.2,
      interest: 60,
      tax: 66.55,
      cfo: 139.65,
      capex: 53.24,
      fcf: 86.41,
      debt: 1000,
      cash: 320.51,
    },
  ];
  const downYears = options?.downYears ?? [
    {
      id: "D1",
      revenue: 1000,
      ebitda: 180,
      interest: 60,
      tax: 50,
      cfo: 70,
      capex: 40,
      fcf: 30,
      debt: 1000,
      cash: 130,
    },
    {
      id: "D2",
      revenue: 1000,
      ebitda: 180,
      interest: 60,
      tax: 50,
      cfo: 70,
      capex: 40,
      fcf: 30,
      debt: 1000,
      cash: 160,
    },
    {
      id: "D3",
      revenue: 1000,
      ebitda: 180,
      interest: 60,
      tax: 50,
      cfo: 70,
      capex: 40,
      fcf: 30,
      debt: 1000,
      cash: 190,
    },
  ];
  const allYears = [
    {
      id: "LTM",
      revenue: 1000,
      ebitda: 200,
      interest: 60,
      tax: 50,
      cfo: 90,
      capex: 40,
      fcf: 50,
      debt: 1000,
      cash: 100,
    },
    ...baseYears,
    ...downYears,
  ];
  const periods: ModelPeriod[] = [
    period("LTM", "ltm", "LTM", "LTM", "2025-12-31"),
    ...baseYears.map((y, idx) =>
      period(
        y.id,
        "base",
        `Base FY202${String(6 + idx)}`,
        `FY2${String(6 + idx)}E`,
        options?.endDates ? `202${String(6 + idx)}-12-31` : null,
        idx + 1,
      ),
    ),
    ...downYears.map((y, idx) =>
      period(
        y.id,
        "downside",
        `Downside FY202${String(6 + idx)}`,
        `FY2${String(6 + idx)}D`,
        options?.endDates ? `202${String(6 + idx)}-12-31` : null,
        idx + 1,
      ),
    ),
  ];

  const cellsOf = (pick: (y: YearInput) => number | null): Record<string, ModelCell> =>
    Object.fromEntries(
      allYears.map((y) => {
        const val = pick(y);
        return [y.id, cell(val === null ? null : String(val))];
      }),
    );

  const row = (
    section: string,
    label: string,
    kind: ModelRow["formatKind"],
    pick: (y: YearInput) => number | null,
  ): ModelRow => ({
    id: `${section}|${label}`,
    label,
    display: label,
    style: "plain",
    groupParentId: null,
    editable: true,
    formatKind: kind,
    unit: null,
    cells: cellsOf(pick),
  });

  const ebitdaLabel =
    basis === "structuring_ebitda"
      ? "Structuring EBITDA"
      : basis === "reported_ebitda"
        ? "EBITDA"
        : "Adj. EBITDA";
  const netLabel =
    basis === "structuring_ebitda" ? "Net leverage on Structuring EBITDA" : "Net leverage";
  const coverLabel =
    basis === "structuring_ebitda" ? "Interest cover on Structuring EBITDA" : "Interest cover";
  const ltmMetricLabel =
    basis === "structuring_ebitda" ? "LTM Structuring EBITDA" : "LTM Adj. EBITDA";

  const bsRows: ModelRow[] = [
    row("Balance sheet", "Total debt", "money", (y) => y.debt),
    row("Balance sheet", "Net debt", "money", (y) =>
      y.debt === null || y.cash === null ? null : y.debt - y.cash,
    ),
  ];
  if (!options?.omitCashRow) {
    bsRows.unshift(row("Balance sheet", "Cash", "money", (y) => y.cash));
  }

  return {
    unit: "USD millions",
    periods,
    sections: [
      {
        id: "is",
        title: "Income statement",
        rows: [
          row("Income statement", "Revenue", "money", (y) => y.revenue),
          row("Income statement", ebitdaLabel, "money", (y) => y.ebitda),
        ],
      },
      {
        id: "cf",
        title: "Cash flow",
        rows: [
          row("Cash flow", "Cash interest", "money", (y) => y.interest),
          row("Cash flow", "Cash taxes and working capital, combined", "money", (y) => y.tax),
          row("Cash flow", "CFO", "money", (y) => y.cfo),
          row("Cash flow", "Capex and intangibles", "money", (y) => y.capex),
          row("Cash flow", "FCF", "money", (y) => y.fcf),
        ],
      },
      { id: "bs", title: "Balance sheet", rows: bsRows },
      {
        id: "cm",
        title: "Credit metrics",
        rows: [
          row("Credit metrics", ltmMetricLabel, "money", (y) => y.ebitda),
          row("Credit metrics", netLabel, "multiple", (y) =>
            y.debt === null || y.cash === null || y.ebitda === null || y.ebitda <= 0
              ? null
              : (y.debt - y.cash) / y.ebitda,
          ),
          row("Credit metrics", coverLabel, "multiple", (y) =>
            y.ebitda === null || y.interest === null || y.interest <= 0
              ? null
              : y.ebitda / y.interest,
          ),
        ],
      },
    ],
    forecastEngine: {
      ebitda_basis: basis,
      downside_mode: downYears.length > 0 ? "drivers" : "none",
      outflow_signs: { interest: 1, capex: 1, tax_wc: 1, dividends: 1, acquisitions: 1 },
      anchor_period_id: "LTM",
      anchor_revenue: "1000",
      anchor_closing_debt: options?.anchorDebt === undefined ? "1000" : options.anchorDebt,
      anchor_closing_cash: "100",
      anchor_undrawn: "100",
      base_years: baseYears.map(makeYear),
      downside_years: downYears.map(makeYear),
    },
  };
}

const kpi = (): SnapshotPayload["kpis"]["liquidity"] => ({
  value: null,
  display: "–",
  unit: null,
  subline: [],
  modelRef: null,
  traceId: "t",
});

const KPIS: SnapshotPayload["kpis"] = {
  creditScore: kpi(),
  valuation: kpi(),
  ltmAdjEbitda: kpi(),
  ltmNetLeverage: kpi(),
  ltmInterestCover: kpi(),
  liquidity: kpi(),
};

describe("scenarioEngine constants and presets", () => {
  it("exports exact BEST_CASE_DELTAS, BEST_CASE_DISCLOSURE, 5 SCENARIO_PRESETS, and SCENARIO_METRICS", () => {
    expect(BEST_CASE_DELTAS).toEqual({
      revenueGrowthPp: 2.5,
      ebitdaMarginPp: 1.0,
      capexPctRevenuePp: -0.3,
      interestRateBps: -50,
    });
    expect(BEST_CASE_DISCLOSURE).toBe(
      "Illustrative upside: Base +2.5pp revenue growth, +1.0pp EBITDA margin, −0.3pp capex, −50bps rate.",
    );
    const expectedPresetIds: readonly ScenarioPresetId[] = [
      "energy-spike",
      "rate-hike",
      "demand-recession",
      "margin-compression",
      "capex-surge",
    ];
    expect(SCENARIO_PRESETS.map((p) => p.id)).toEqual(expectedPresetIds);
    expect(SCENARIO_METRICS.netLevExit).toMatchObject({
      lowerIsBetter: true,
      directional: true,
      unit: "x",
    });
    expect(SCENARIO_METRICS.cumFcf).toMatchObject({
      lowerIsBetter: false,
      directional: true,
      unit: "money",
    });
    expect(SCENARIO_METRICS.minCash).toMatchObject({
      lowerIsBetter: false,
      directional: false,
      unit: "money",
    });
    expect(SCENARIO_METRICS.intCovExit).toMatchObject({
      lowerIsBetter: false,
      directional: true,
      unit: "x",
    });
  });

  it("applyPresetToCase layers deltas onto allDeltas and yearOverrides, clamping to DRIVER_BOUNDS", () => {
    let side: CaseAssumptions = setAllDriverDelta(
      DEFAULT_CASE_ASSUMPTIONS,
      "revenueGrowthPp",
      2,
      3,
    );
    side = setYearDriverDelta(side, "revenueGrowthPp", 0, 0, 3);
    side = setAllDriverDelta(side, "ebitdaMarginPp", -14, 3);

    const applied = applyPresetToCase(side, { revenueGrowthPp: -5, ebitdaMarginPp: -2 }, 3);
    expect(applied.allDeltas).toEqual({ revenueGrowthPp: -3, ebitdaMarginPp: -15 });
    expect(applied.yearOverrides).toEqual({ revenueGrowthPp: { 0: -5 } });
    expect(applied.deltas).toEqual({
      revenueGrowthPp: [-5, -3, -3],
      ebitdaMarginPp: [-15, -15, -15],
    });

    // Reverting cancels back to canonical empty case.
    const reverted = applyPresetToCase(
      setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "interestRateBps", 200, 3),
      { interestRateBps: -200 },
      3,
    );
    expect(reverted).toEqual(DEFAULT_CASE_ASSUMPTIONS);
  });
});

describe("buildScenarioLens", () => {
  it("uses the entered FCF at full precision in scenario totals", () => {
    const lens = buildScenarioLens(makeModel(), KPIS, DEFAULT_MODEL_ASSUMPTIONS, {
      [cellKey("Cash flow|FCF", "B1")]: 61.0000005,
    });
    expect(lens?.base.cumFcf).toBe(220.5100005);
  });

  it("keeps exact cumulative FCF across cancellation before converting to numbers", () => {
    const model = makeModel();
    const fcf = model.sections
      .find((section) => section.title === "Cash flow")
      ?.rows.find((row) => row.label === "FCF");
    if (fcf === undefined) throw new Error("Missing fixture FCF row");
    fcf.cells = {
      ...fcf.cells,
      B1: cell("10000000000000000.1"),
      B2: cell("0.2"),
      B3: cell("-10000000000000000"),
    };
    const lens = buildScenarioLens(model, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.base.cumFcf).toBe(0.3);
  });

  it("returns null on a historic-only model with no base_years", () => {
    const model = makeModel({ baseYears: [], downYears: [] });
    expect(buildScenarioLens(model, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {})).toBeNull();
  });

  it("computes Best, Base, and Worst via evaluateModel without hardcoded tax rates", () => {
    const model = makeModel();
    const lens = buildScenarioLens(model, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens).not.toBeNull();
    if (lens === null) return;

    expect(lens.ebitdaBasis).toBe("adj_ebitda");
    expect(lens.basisLabel).toBe("Adj. EBITDA");
    expect(lens.years.map((y) => y.compactLabel)).toEqual(["FY26E", "FY27E", "FY28E"]);

    const base: ScenarioCaseOutcome = lens.base;
    const best: ScenarioCaseOutcome = lens.best;
    const worst: ScenarioCaseOutcome | null = lens.worst;

    // Base baseline exact sums: cumFcf = 61 + 73.1 + 86.41 = 220.51; minCash = 161; exit lev = (1000 - 320.51) / 266.2
    expect(base.cumFcf).toBeCloseTo(220.51, 5);
    expect(base.minCash).toBeCloseTo(161, 5);
    expect(base.netLevExit).toBeCloseTo((1000 - 320.51) / 266.2, 5);
    expect(base.intCovExit).toBeCloseTo(266.2 / 60, 5);

    // Worst baseline: 30 + 30 + 30 = 90; minCash = 130; exit lev = (1000 - 190) / 180 = 4.5x
    expect(worst?.cumFcf).toBeCloseTo(90, 5);
    expect(worst?.minCash).toBeCloseTo(130, 5);
    expect(worst?.netLevExit).toBeCloseTo(4.5, 5);

    // Best is strictly stronger than Base.
    expect(best.cumFcf).toBeGreaterThan(base.cumFcf ?? 0);
    expect(best.netLevExit).toBeLessThan(base.netLevExit ?? 99);

    // Preset overlay moves both Base and Worst.
    const presetLens = buildScenarioLens(
      model,
      KPIS,
      DEFAULT_MODEL_ASSUMPTIONS,
      {},
      {
        interestRateBps: 200,
      },
    );
    expect(presetLens?.base.cumFcf).toBeLessThan(base.cumFcf ?? 0);
    expect(presetLens?.worst?.cumFcf).toBeLessThan(worst?.cumFcf ?? 0);
  });

  it("supports structuring_ebitda basis and exposes basisLabel", () => {
    const model = makeModel({ basis: "structuring_ebitda" });
    const lens = buildScenarioLens(model, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.ebitdaBasis).toBe("structuring_ebitda");
    expect(lens?.basisLabel).toBe("Structuring EBITDA");
    expect(lens?.base.netLevExit).toBeCloseTo((1000 - 320.51) / 266.2, 5);
    expect(lens?.base.intCovExit).toBeCloseTo(266.2 / 60, 5);
  });

  it("sets worst to null when downside_years is empty and nulls worst.cumFcf when downside is shorter", () => {
    const noDownside = makeModel({ downYears: [] });
    expect(buildScenarioLens(noDownside, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {})?.worst).toBeNull();

    const shorter = makeModel({
      downYears: [
        {
          id: "D1",
          revenue: 1000,
          ebitda: 180,
          interest: 60,
          tax: 50,
          cfo: 70,
          capex: 40,
          fcf: 30,
          debt: 1000,
          cash: 130,
        },
        {
          id: "D2",
          revenue: 1000,
          ebitda: 180,
          interest: 60,
          tax: 50,
          cfo: 70,
          capex: 40,
          fcf: 30,
          debt: 1000,
          cash: 160,
        },
      ],
    });
    const lens = buildScenarioLens(shorter, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.worst).not.toBeNull();
    expect(lens?.worst?.netLevByYear[0]).toBeCloseTo((1000 - 130) / 180, 5);
    expect(lens?.worst?.netLevByYear[1]).toBeCloseTo((1000 - 160) / 180, 5);
    expect(lens?.worst?.netLevByYear[2]).toBeNull();
    expect(lens?.worst?.netLevExit).toBeNull();
    expect(lens?.worst?.cumFcf).toBeNull();
    expect(lens?.worst?.minCash).toBeNull();
  });

  it("nulls worst.minCash when any aligned downside year has a missing cash cell", () => {
    const missingMidCash = makeModel({
      downYears: [
        {
          id: "D1",
          revenue: 1000,
          ebitda: 180,
          interest: 60,
          tax: 50,
          cfo: 70,
          capex: 40,
          fcf: 30,
          debt: 1000,
          cash: 130,
        },
        {
          id: "D2",
          revenue: 1000,
          ebitda: 180,
          interest: 60,
          tax: 50,
          cfo: 70,
          capex: 40,
          fcf: 30,
          debt: 1000,
          cash: null,
        },
        {
          id: "D3",
          revenue: 1000,
          ebitda: 180,
          interest: 60,
          tax: 50,
          cfo: 70,
          capex: 40,
          fcf: 30,
          debt: 1000,
          cash: 190,
        },
      ],
    });
    const lens = buildScenarioLens(missingMidCash, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.worst).not.toBeNull();
    expect(lens?.worst?.minCash).toBeNull();
  });

  it("returns null for missing rows instead of fabricating zeros", () => {
    const noCash = makeModel({ omitCashRow: true });
    const lens = buildScenarioLens(noCash, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.base.minCash).toBeNull();
    expect(lens?.worst?.minCash).toBeNull();
  });
});

describe("computeTornado sensitivity and edge cases", () => {
  it("evaluates eligible drivers across intensities and builds neutral read for minCash", () => {
    const model = makeModel();
    const lens = buildScenarioLens(model, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens).not.toBeNull();
    if (lens === null) return;

    const intensities: readonly TornadoIntensity[] = [0.5, 1, 1.5];
    const [evalHalf, eval1, evalOneHalf] = intensities.map((intensity) =>
      lens.computeTornado(intensity),
    );
    expect(evalHalf).toBeDefined();
    expect(eval1).toBeDefined();
    expect(evalOneHalf).toBeDefined();
    if (evalHalf === undefined || eval1 === undefined || evalOneHalf === undefined) return;

    const eval1Cached = lens.computeTornado(1);
    expect(eval1Cached).toBe(eval1);
    expect(eval1.forMetric("cumFcf")).toBe(eval1.forMetric("cumFcf"));

    const levHalf: TornadoResult = evalHalf.forMetric("netLevExit");
    const lev1: TornadoResult = eval1.forMetric("netLevExit");
    const levOneHalf: TornadoResult = evalOneHalf.forMetric("netLevExit");
    expect(lev1.bars).toHaveLength(4);
    expect(lev1.bars[0]?.low).not.toBeNull();
    expect(lev1.bars[0]?.high).not.toBeNull();
    // Intensity 1.5 produces wider spread than intensity 1, which is wider than intensity 0.5.
    const barSpan = (res: TornadoResult): number =>
      Math.abs((res.bars[0]?.high ?? 0) - (res.bars[0]?.low ?? 0));
    const spanHalf = barSpan(levHalf);
    const span1 = barSpan(lev1);
    const spanOneHalf = barSpan(levOneHalf);
    expect(spanOneHalf > span1 && span1 > spanHalf).toBe(true);
    expect(span1).toBeGreaterThan(spanHalf);
    expect(lev1.read).toMatch(/skewed|roughly symmetric/);
    expect(levOneHalf.bars.find((b) => b.driver === "interestRateBps")?.swingLabel).toBe("±150bps");

    // minCash is direction-neutral per DESIGN.md:307.
    const cash: TornadoResult = eval1.forMetric("minCash");
    expect(cash.read).toMatch(/higher/i);
    expect(cash.read).toMatch(/lower/i);
    expect(cash.read).not.toMatch(/favorable|adverse|upside-skewed|downside-skewed/i);
  });

  it("checks full driver preconditions on base_years (drops interest when opening debt missing)", () => {
    const singleYearNoDebt = makeModel({
      anchorDebt: null,
      baseYears: [
        {
          id: "B1",
          revenue: 1100,
          ebitda: 220,
          interest: 60,
          tax: 55,
          cfo: 105,
          capex: null,
          fcf: 105,
          debt: 1000,
          cash: 161,
        },
      ],
      downYears: [],
    });
    const lens = buildScenarioLens(singleYearNoDebt, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.eligibleDrivers).toEqual(["revenueGrowthPp", "ebitdaMarginPp"]);
    const bars = lens?.computeTornado(1).forMetric("cumFcf").bars ?? [];
    expect(bars.map((b) => b.driver)).toEqual(["ebitdaMarginPp", "revenueGrowthPp"]);
  });

  it("preserves null flanks on negative EBITDA denominator breakdown and surfaces breakdown read", () => {
    // Base EBITDA margin is 1% (10 on 1000 revenue), so -1.5pp swing makes EBITDA negative (-5).
    const thinMargin = makeModel({
      baseYears: [
        {
          id: "B1",
          revenue: 1000,
          ebitda: 10,
          interest: 5,
          tax: 2,
          cfo: 3,
          capex: 1,
          fcf: 2,
          debt: 100,
          cash: 102,
        },
      ],
      downYears: [],
    });
    const lens = buildScenarioLens(thinMargin, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    const res = lens?.computeTornado(1).forMetric("netLevExit");
    const marginBar = res?.bars.find((b) => b.driver === "ebitdaMarginPp");
    expect(marginBar).toBeDefined();
    expect(marginBar?.low).toBeNull();
    expect(marginBar?.high).not.toBeNull();
    // Breakdown bar stays at the top and read explicitly explains denominator breakdown without "upside-skewed".
    expect(res?.bars[0]?.driver).toBe("ebitdaMarginPp");
    expect(res?.read).toMatch(/denominator|undefined/i);
    expect(res?.read).not.toMatch(/upside-skewed/i);
  });

  it("preserves null flank when interest drops to zero on intCovExit", () => {
    // Opening debt = 1000, interest = 10 (1.0% = 100bps). A -100bps swing drops interest to 0 (ratio null).
    const lowInterest = makeModel({
      baseYears: [
        {
          id: "B1",
          revenue: 1000,
          ebitda: 200,
          interest: 10,
          tax: 50,
          cfo: 140,
          capex: 40,
          fcf: 100,
          debt: 1000,
          cash: 200,
        },
      ],
      downYears: [],
    });
    const lens = buildScenarioLens(lowInterest, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    const res = lens?.computeTornado(1).forMetric("intCovExit");
    const rateBar = res?.bars.find((b) => b.driver === "interestRateBps");
    expect(rateBar?.low).toBeNull();
    expect(rateBar?.high).not.toBeNull();
    expect(res?.bars[0]?.driver).toBe("interestRateBps");
    expect(res?.read).toMatch(/denominator|undefined/i);
  });

  it("tracks clamped flanks and reports driver-bound clipping instead of natural skew", () => {
    const model = makeModel();
    const lowClipped = {
      ...DEFAULT_MODEL_ASSUMPTIONS,
      base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "ebitdaMarginPp", -14, 3),
    };
    const lensLow = buildScenarioLens(model, KPIS, lowClipped, {});
    const levLow = lensLow?.computeTornado(1).forMetric("netLevExit");
    const marginLow = levLow?.bars.find((b) => b.driver === "ebitdaMarginPp");
    expect(marginLow).toMatchObject({ clampedLow: true, clampedHigh: false });
    expect(levLow?.bars[0]?.driver).toBe("ebitdaMarginPp");
    expect(levLow?.read).toContain("clipped at a driver bound");
    expect(levLow?.read).not.toMatch(/skew/i);

    const cashLow = lensLow?.computeTornado(1).forMetric("minCash");
    expect(cashLow?.bars[0]?.driver).toBe("ebitdaMarginPp");
    expect(cashLow?.read).toContain("clipped at a driver bound");

    const highClipped = {
      ...DEFAULT_MODEL_ASSUMPTIONS,
      base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "ebitdaMarginPp", 14, 3),
    };
    const lensHigh = buildScenarioLens(model, KPIS, highClipped, {});
    const marginHigh = lensHigh
      ?.computeTornado(1)
      .forMetric("cumFcf")
      .bars.find((b) => b.driver === "ebitdaMarginPp");
    expect(marginHigh).toMatchObject({ clampedLow: false, clampedHigh: true });
  });

  it("handles zero sensitivity across multiple eligible drivers without claiming 'far wider'", () => {
    const zeroModel = makeModel({
      anchorDebt: "0",
      baseYears: [
        {
          id: "B1",
          revenue: 0,
          ebitda: 0,
          interest: 0,
          tax: 0,
          cfo: 0,
          capex: null,
          fcf: 0,
          debt: 0,
          cash: 50,
        },
      ],
      downYears: [],
    });
    const lens = buildScenarioLens(zeroModel, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens?.eligibleDrivers).toEqual(["revenueGrowthPp", "interestRateBps"]);
    const res = lens?.computeTornado(1).forMetric("cumFcf");
    expect(res?.read).toContain("no sensitivity across eligible factors");
    expect(res?.read).not.toContain("far wider than any other factor");
    expect(res?.read).not.toMatch(/skew/i);
  });

  it("uses 'produces an unavailable figure' rather than 'breaks the ratio denominator' for non-ratio metrics", () => {
    const fcfRead = buildTornadoRead(
      SCENARIO_METRICS.cumFcf,
      [
        {
          driver: "ebitdaMarginPp",
          label: "EBITDA margin",
          swingLabel: "±1.5pp",
          low: null,
          high: 250,
        },
      ],
      200,
    );
    expect(fcfRead).toContain("produces an unavailable figure");
    expect(fcfRead).not.toContain("breaks the ratio denominator");

    const cashRead = buildTornadoRead(
      SCENARIO_METRICS.minCash,
      [
        {
          driver: "ebitdaMarginPp",
          label: "EBITDA margin",
          swingLabel: "±1.5pp",
          low: 120,
          high: null,
        },
      ],
      160,
    );
    expect(cashRead).toContain("produces an unavailable figure");
    expect(cashRead).not.toContain("breaks the ratio denominator");
    expect(cashRead).toContain("on one flank");
    expect(cashRead).not.toContain("on the stressed flank");
  });

  it("M1: uses direction-neutral read for negative net leverage multiples (net-cash issuer)", () => {
    const netCashModel = makeModel({
      anchorDebt: "100",
      baseYears: [
        {
          id: "B1",
          revenue: 1000,
          ebitda: 100,
          interest: 5,
          tax: 15,
          cfo: 80,
          capex: 20,
          fcf: 60,
          debt: 100,
          cash: 300,
        },
      ],
      downYears: [],
    });
    const lens = buildScenarioLens(netCashModel, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(lens).not.toBeNull();
    if (lens === null) return;
    expect(lens.base.netLevExit).toBeCloseTo(-2.0, 5);

    const res = lens.computeTornado(1).forMetric("netLevExit");
    const top = res.bars[0];
    expect(top?.low).not.toBeNull();
    expect(top?.high).not.toBeNull();
    expect((top?.low ?? 0) < 0 && (top?.high ?? 0) < 0).toBe(true);
    expect(res.read).toMatch(/exit net leverage/);
    expect(res.read).toMatch(/higher/);
    expect(res.read).toMatch(/lower/);
    expect(res.read).not.toMatch(/adverse|upside|skew/i);
  });

  it("Claude L-2: builds dynamic bestDisclosure from actually supplied and non-clamped upside drivers", () => {
    const fullLens = buildScenarioLens(makeModel(), KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(fullLens?.bestDisclosure).toBe(BEST_CASE_DISCLOSURE);

    const noCapexNoDebt = makeModel({
      anchorDebt: null,
      baseYears: [
        {
          id: "B1",
          revenue: 1100,
          ebitda: 220,
          interest: 60,
          tax: 55,
          cfo: 105,
          capex: null,
          fcf: 105,
          debt: 1000,
          cash: 161,
        },
      ],
      downYears: [],
    });
    const partialLens = buildScenarioLens(noCapexNoDebt, KPIS, DEFAULT_MODEL_ASSUMPTIONS, {});
    expect(partialLens?.bestDisclosure).toBe(
      "Illustrative upside: Base +2.5pp revenue growth, +1.0pp EBITDA margin.",
    );
    expect(partialLens?.bestDisclosure).not.toContain("capex");
    expect(partialLens?.bestDisclosure).not.toContain("rate");

    const maxedRev = {
      ...DEFAULT_MODEL_ASSUMPTIONS,
      base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 25, 3),
    };
    const maxedLens = buildScenarioLens(makeModel(), KPIS, maxedRev, {});
    expect(maxedLens?.bestDisclosure).not.toContain("+2.5pp revenue growth");
    expect(maxedLens?.bestDisclosure).toContain("+1.0pp EBITDA margin");

    const nearMaxRev = {
      ...DEFAULT_MODEL_ASSUMPTIONS,
      base: setAllDriverDelta(DEFAULT_CASE_ASSUMPTIONS, "revenueGrowthPp", 24, 3),
    };
    const clippedLens = buildScenarioLens(makeModel(), KPIS, nearMaxRev, {});
    expect(clippedLens?.bestDisclosure).toContain("+1.0pp revenue growth (clipped at bound)");
  });
});
