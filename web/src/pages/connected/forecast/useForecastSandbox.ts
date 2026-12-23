import { useMemo, useState } from "react";
import { parseBigDecimal, toExactString } from "@/snapshot/engines/bigDecimal";
import {
  cellKey,
  clampDriverDelta,
  DEFAULT_CASE_ASSUMPTIONS,
  evaluateModel,
} from "@/snapshot/engines/modelEngine";
import type { ForecastYearBaseline, ModelCell, ModelRow, SnapshotPayload } from "@/snapshot/types";
import { gridOf } from "../visuals/legacyForecastGrid";
import { fiscalYear, isForecastPeriod } from "../visuals/scenarioPeriods";
import { record, word } from "../visuals/visualData";
import type { SandboxControlsProps } from "./SandboxControls";

const ZERO_DELTAS = {
  revenueGrowthPp: 0,
  ebitdaMarginPp: 0,
  capexPctRevenuePp: 0,
  taxWcPp: 0,
};
export type SandboxDriver = keyof typeof ZERO_DELTAS;

const INCOME = "Income statement";
const CASH_FLOW = "Cash flow";
// Report labels are kept distinct from the row names used by the Snapshot engine.
const ROWS = [
  ["revenue", INCOME, "Revenue", ["Revenue"], "Revenue"],
  [
    "ebitda",
    INCOME,
    "EBITDA",
    ["EBITDA (as named in Financial foundation)", "Adj EBITDA (EBITDA As Defined)"],
    "EBITDA",
  ],
  ["interest", CASH_FLOW, "Cash interest", ["Interest", "Cash interest"], null],
  [
    "tax_wc",
    CASH_FLOW,
    "Cash taxes and working capital, combined",
    ["Cash taxes and working capital, combined"],
    "Cash taxes and working capital",
  ],
  ["cfo", CASH_FLOW, "CFO", ["Model cash from operations"], null],
  ["capex", CASH_FLOW, "Capex and intangibles", ["Capital expenditure (outflow)"], "Capex"],
  ["fcf", CASH_FLOW, "FCF", ["Cash proxy (not issuer free cash flow)"], "Cash proxy"],
] as const;

// The report supplies no Snapshot KPI links for this projection. No issuer KPI is synthesized.
const UNLINKED_KPI = {
  value: null,
  display: "–",
  unit: null,
  subline: [],
  modelRef: null,
  traceId: "",
};
const NO_SNAPSHOT_KPIS: SnapshotPayload["kpis"] = {
  creditScore: UNLINKED_KPI,
  valuation: UNLINKED_KPI,
  ltmAdjEbitda: UNLINKED_KPI,
  ltmNetLeverage: UNLINKED_KPI,
  ltmInterestCover: UNLINKED_KPI,
  liquidity: UNLINKED_KPI,
};

function exactAmount(value: unknown) {
  const exact = word(value);
  return /^[+-]?\d{1,38}(?:\.\d{1,38})?$/u.test(exact) ? exact : null;
}

function openingRevenue(input: Record<string, unknown> | undefined, currency: string) {
  const { base, scale, currency: stated } = input ?? {};
  if (stated != null && stated !== currency) return null;
  if (scale != null && scale !== 1 && scale !== 1000) return null;
  const raw = exactAmount(record(record(base).revenue).amount);
  const amount = parseBigDecimal(raw);
  if (amount === null || amount.coef <= 0n) return null;
  return scale === 1000 ? toExactString({ ...amount, exp: amount.exp - 3 }) : raw;
}

function sandboxModel(
  cashflow: unknown,
  input: Record<string, unknown> | undefined,
  units: string,
) {
  const grid = gridOf(cashflow);
  const currency = /^([A-Z]{3}) millions$/u.exec(units)?.[1];
  if (!grid || !currency) return null;
  const columns = grid.columns.flatMap(({ label, group, end }, index) => {
    const year = fiscalYear(label);
    return group === "Base case" && isForecastPeriod(label) && year !== null
      ? [{ label, end, index, year }]
      : [];
  });
  columns.sort((first, second) => first.year - second.year);
  if (
    columns.length === 0 ||
    columns.some(({ year }, index) => index > 0 && columns[index - 1]?.year !== year - 1)
  )
    return null;

  const periods: SnapshotPayload["model"]["periods"] = columns.map(({ label, end }, yearIndex) => ({
    id: label,
    label,
    compactLabel: label,
    group: "base",
    endDate: end || null,
    yearIndex,
  }));
  const rows = ROWS.map(([id, title, engineLabel, aliases, comparisonLabel]) => {
    const matches = grid.rows.filter((row) => aliases.some((alias) => row.label === alias));
    const source = matches.length === 1 ? matches[0] : undefined;
    const label =
      id === "ebitda" && source?.label.startsWith("Adj EBITDA") ? "Adj. EBITDA" : engineLabel;
    const cells: Record<string, ModelCell> = {};
    for (const column of columns) {
      const cell = source?.cells[column.index];
      cells[column.label] = {
        value: cell?.status === "value" ? exactAmount(cell.exact) : null,
        display: word(cell?.display) || "Not recorded",
        reason: word(cell?.reason) || null,
        traceId: null,
      };
    }
    const row: ModelRow = {
      id,
      label,
      display: label,
      style: "",
      groupParentId: null,
      editable: false,
      formatKind: "money",
      unit: units,
      cells,
    };
    return { row, title, comparisonLabel, sourceLabel: source?.label };
  });

  const byId = new Map(rows.map(({ row }) => [row.id, row]));
  const base_years: ForecastYearBaseline[] = periods.map(({ id }) => {
    const value = (key: string) => byId.get(key)?.cells[id]?.value ?? null;
    // This is an aggregate cash-proxy comparison. Use the published combined tax/WC row so
    // applying the single adjustment never attributes it to either individual component.
    return {
      period_id: id,
      revenue: value("revenue"),
      ebitda: value("ebitda"),
      interest: value("interest"),
      tax_wc: value("tax_wc"),
      cfo: value("cfo"),
      capex: value("capex"),
      fcf: value("fcf"),
      closing_debt: null,
      closing_cash: null,
      undrawn: null,
      liquidity: null,
      net_debt: null,
      drivers: {},
    };
  });
  const anchor = openingRevenue(input, currency);
  const hasSales = base_years.every(({ revenue }) => (parseBigDecimal(revenue)?.coef ?? 0n) > 0n);
  const available = {
    revenueGrowthPp: hasSales && anchor !== null,
    ebitdaMarginPp: hasSales && base_years.every(({ ebitda }) => ebitda !== null),
    capexPctRevenuePp: hasSales && base_years.every(({ capex }) => capex !== null),
    taxWcPp: hasSales && base_years.every(({ tax_wc }) => tax_wc !== null),
  };
  const model: SnapshotPayload["model"] = {
    unit: units,
    periods,
    sections: [INCOME, CASH_FLOW].map((title) => ({
      id: title,
      title,
      rows: rows.filter((entry) => entry.title === title).map(({ row }) => row),
    })),
    forecastEngine: {
      ebitda_basis: byId.get("ebitda")?.label === "Adj. EBITDA" ? "adj_ebitda" : "reported_ebitda",
      downside_mode: "none",
      outflow_signs: {},
      anchor_period_id: null,
      anchor_revenue: anchor,
      anchor_closing_debt: null,
      anchor_closing_cash: null,
      anchor_undrawn: null,
      base_years,
      downside_years: [],
    },
  };
  return { model, rows, available };
}

export function useForecastSandbox(
  cashflow: unknown,
  input: Record<string, unknown> | undefined,
  units: string,
) {
  const [mode, setMode] = useState<SandboxControlsProps["mode"]>("baseline");
  const [deltas, setDeltas] = useState(ZERO_DELTAS);
  const dirty = Object.values(deltas).some((value) => value !== 0);
  const scenario = useMemo(
    () => (mode === "sandbox" ? sandboxModel(cashflow, input, units) : null),
    [mode, cashflow, input, units],
  );
  const available = scenario?.available;
  const comparison = useMemo(() => {
    if (!scenario) return null;
    const { model, rows, available } = scenario;
    const drivers = Object.entries(deltas).filter(
      ([driver, value]) => value !== 0 && available[driver as SandboxDriver],
    );
    const results =
      dirty && drivers.length
        ? evaluateModel(
            model,
            NO_SNAPSHOT_KPIS,
            {
              base: {
                ...DEFAULT_CASE_ASSUMPTIONS,
                deltas: Object.fromEntries(
                  drivers.map(([driver, value]) => [driver, model.periods.map(() => value)]),
                ),
              },
              downside: DEFAULT_CASE_ASSUMPTIONS,
            },
            {},
          )
        : null;
    return model.periods.flatMap((period) =>
      rows.flatMap(({ row, comparisonLabel, sourceLabel }) => {
        if (!comparisonLabel) return [];
        const cell = row.cells[period.id];
        const baseline = cell?.value == null ? "Not recorded" : cell.display;
        const evaluated = results?.cells[cellKey(row.id, period.id)];
        return [
          {
            period: period.label,
            label: comparisonLabel,
            sourceLabel,
            baseline,
            sandbox: evaluated?.isScrubbed ? evaluated.display : baseline,
          },
        ];
      }),
    );
  }, [scenario, deltas, dirty]);

  function setDelta(driver: SandboxDriver, value: number) {
    if (!available?.[driver]) return;
    const delta = clampDriverDelta(driver, value);
    setDeltas((current) => (current[driver] === delta ? current : { ...current, [driver]: delta }));
  }

  function reset() {
    setDeltas(ZERO_DELTAS);
  }

  return { mode, deltas, dirty, available, comparison, setMode, setDelta, reset };
}
