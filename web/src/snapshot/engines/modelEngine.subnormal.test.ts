import { expect, it } from "vitest";
import { makePayload } from "../components/payload.fixture";
import type { CaseAssumptions, ForecastYearBaseline, ModelPeriod } from "../types";
import {
  countModelChanges,
  DEFAULT_MODEL_ASSUMPTIONS,
  evaluateModel,
  materializeCase,
} from "./modelEngine";

const years = [
  { id: "B1", revenue: "1100.000000", tax: "55" },
  { id: "B2", revenue: "1210.000000", tax: "60.5" },
  { id: "B3", revenue: "1331.000000", tax: "66.55" },
];

function forecastFixture() {
  const { model, kpis } = makePayload();
  const periods: ModelPeriod[] = years.map(({ id }, yearIndex) => ({
    id,
    label: id,
    compactLabel: id,
    group: "base",
    endDate: null,
    yearIndex,
  }));
  const baseline: ForecastYearBaseline[] = years.map(({ id, revenue, tax }) => ({
    period_id: id,
    revenue,
    tax_wc: tax,
    ebitda: null,
    interest: null,
    cfo: null,
    capex: null,
    fcf: null,
    closing_debt: null,
    closing_cash: null,
    undrawn: null,
    liquidity: null,
    net_debt: null,
    drivers: {},
  }));
  return {
    kpis,
    model: {
      ...model,
      periods: [...model.periods, ...periods],
      sections: [
        {
          id: "is",
          title: "Income statement",
          rows: [
            {
              id: "revenue",
              label: "Revenue",
              display: "Revenue",
              style: "plain",
              groupParentId: null,
              editable: true,
              formatKind: "money" as const,
              unit: "$m",
              cells: Object.fromEntries(
                years.map(({ id, revenue }) => [
                  id,
                  { value: revenue, display: revenue, traceId: null, reason: null },
                ]),
              ),
            },
          ],
        },
      ],
      forecastEngine: {
        ...model.forecastEngine,
        anchor_period_id: "ltm",
        anchor_revenue: "1000",
        base_years: baseline,
      },
    },
  };
}

const subnormals: CaseAssumptions["deltas"] = {
  revenueGrowthPp: [-5e-324, 5e-324, -5e-324],
  taxWcPp: [0, 0, -5e-324],
};

it("normalizes tiny deltas and keeps a zero pin against a nonzero default", () => {
  const actual = materializeCase(
    { revenueGrowthPp: 5e-324, taxWcPp: -1e-12 },
    { revenueGrowthPp: { 0: -5e-324, 1: 1e-12 }, taxWcPp: { 1: 5e-324 } },
    false,
    3,
  );
  expect(actual).toEqual({
    deltas: { revenueGrowthPp: [0, 1e-12, 0], taxWcPp: [-1e-12, 0, -1e-12] },
    allDeltas: { taxWcPp: -1e-12 },
    yearOverrides: { revenueGrowthPp: { 1: 1e-12 }, taxWcPp: { 1: 0 } },
    cashSweep: false,
  });
});

it("returns the written three-year baseline for the subnormal counterexample", () => {
  const { model, kpis } = forecastFixture();
  const assumptions = {
    ...DEFAULT_MODEL_ASSUMPTIONS,
    base: { deltas: subnormals, cashSweep: false },
  };
  const actual = evaluateModel(model, kpis, assumptions, {});

  expect(actual).toEqual(evaluateModel(model, kpis, DEFAULT_MODEL_ASSUMPTIONS, {}));
  expect(actual.hasAnyChanges).toBe(false);
  expect(countModelChanges(assumptions, 3, 0)).toBe(0);
  for (const { id, revenue } of years) {
    expect(actual.cells[`revenue:${id}`]).toMatchObject({
      exactText: revenue,
      display: revenue,
      isScrubbed: false,
    });
  }
});

it("preserves a real growth edit when later years also contain subnormals", () => {
  const { model, kpis } = forecastFixture();
  const assumptions = {
    ...DEFAULT_MODEL_ASSUMPTIONS,
    base: {
      deltas: { ...subnormals, revenueGrowthPp: [1, 5e-324, -5e-324] },
      cashSweep: false,
    },
  };
  const actual = evaluateModel(model, kpis, assumptions, {});

  expect(years.map(({ id }) => actual.cells[`revenue:${id}`]?.exactText)).toEqual([
    "1110.000000",
    "1221.000000",
    "1343.100000",
  ]);
});
