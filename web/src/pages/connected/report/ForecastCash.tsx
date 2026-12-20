import { useState } from "react";
import { Segmented } from "@/components/kit/Segmented";
import { decimalText, readDecimal, tenTo } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { gridOf, type Grid } from "../visuals/legacyForecastGrid";
import { fiscalYear, isForecastPeriod } from "../visuals/scenarioPeriods";
import { lenderMoney } from "../visuals/forecastLenderRows";
import { useForecastWidth } from "../visuals/useForecastWidth";
import { record, word } from "../visuals/visualData";
import { unitLabel } from "../moneyUnits";
import { drawnGapReason } from "./forecastData";
import type { ForecastSelection, ForecastSource } from "./ForecastRecord";
import { Waterfall, type WaterfallRow } from "./leads/kit/marks/Waterfall";
import { GapNote, Tile } from "./overview/Tile";

const TITLE = "Sources and uses";
const VIEWS = [
  { key: "chart", label: "Chart" },
  { key: "table", label: "Table" },
] as const;

// These are the operands of the model's published opening-to-closing cash calculation.
const CASH_LINES = [
  { label: "Opening cash", kind: "level" },
  { label: "Cash proxy (not issuer free cash flow)", kind: "step" },
  { label: "Distributions", kind: "step", deduction: true },
  { label: "Debt repayment", kind: "step", deduction: true },
  { label: "Closing cash", kind: "closing" },
] as const;
type CashLine = (typeof CASH_LINES)[number];
type CashAmount = NonNullable<ReturnType<typeof readDecimal>>;
type CashReading = {
  line: CashLine;
  exact: string;
  amount: CashAmount | null;
  gap: string;
};

function cashYears(cashflow: Record<string, unknown>, group: string | undefined) {
  const years = new Map<number, { grid: Grid; index: number }[]>();
  for (const grid of [gridOf(cashflow), gridOf(cashflow.other)]) {
    grid?.columns.forEach((column, index) => {
      const year = fiscalYear(column.label);
      if (column.group !== group || year === null || !isForecastPeriod(column.label)) return;
      const seen = years.get(year) ?? [];
      seen.push({ grid, index });
      years.set(year, seen);
    });
  }
  return [...years].sort(([left], [right]) => left - right);
}

function cashReading(grid: Grid, index: number, line: CashLine): CashReading {
  const matches = grid.rows.filter(
    ({ label, kind }) => label === line.label && (!kind || kind === "money"),
  );
  if (matches.length > 1)
    return { line, exact: "", amount: null, gap: "The model publishes more than one line." };
  const cell = matches[0]?.cells[index];
  const exact = cell?.status === "value" ? word(cell.exact) : "";
  const amount = readDecimal(exact);
  const gap = drawnGapReason(word(cell?.reason)) || "No value published.";
  if (!amount) return { line, exact: "", amount: null, gap };
  // A payment is recorded as a magnitude on this model basis.
  if ("deduction" in line && amount.n < 0n)
    return {
      line,
      exact,
      amount: null,
      gap: "A negative payment has no stated movement direction.",
    };
  return {
    line,
    exact,
    amount: "deduction" in line ? { ...amount, n: -amount.n } : amount,
    gap: "",
  };
}

/** Test the roll-forward with the exact model decimals. It never supplies a missing movement. */
function cashReconciles(readings: CashReading[]) {
  const amounts = readings.flatMap(({ amount }) => (amount ? [amount] : []));
  if (amounts.length !== readings.length) return undefined;
  const scale = Math.max(...amounts.map(({ places }) => places));
  const [closing, ...walk] = amounts.reverse().map(({ n, places }) => n * tenTo(scale - places));
  return closing === walk.reduce((sum, value) => sum + value, 0n);
}

/** A thousands model draws as millions, as the Forecast grid does: one notation per figure. */
function drawnMoney(exact: string, units: string) {
  return lenderMoney(exact, units) ?? { exact, unit: units };
}

function waterfallRows(readings: CashReading[], units: string) {
  const reconciles = cashReconciles(readings);
  return readings.flatMap(({ line, amount }): WaterfallRow[] => {
    const { label, kind } = line;
    const of = kind === "step" ? "step" : "level";
    if (!amount) return [{ kind: "gap", label, reason: "–", of }];
    const { exact: number, unit } = drawnMoney(decimalText(amount.n, amount.places), units);
    const value = Number(number);
    if (!Number.isFinite(value) || Math.abs(value) > Number.MAX_SAFE_INTEGER)
      return [{ kind: "gap", label, reason: "See table", of }];
    const row: WaterfallRow = {
      kind,
      label,
      value,
      text: displayNumber(number, unit, kind === "step" ? "table" : "inline"),
    };
    if (kind === "closing" && reconciles === false)
      return [
        {
          kind: "gap",
          label: "Cash reconciliation",
          reason: "Movements do not tie to closing cash.",
        },
        row,
      ];
    return [row];
  });
}

function CashChart({ readings, units }: { readings: CashReading[]; units: string }) {
  const { ref, width } = useForecastWidth(320);
  return (
    <div ref={ref} className="min-w-0">
      <Waterfall
        rows={waterfallRows(readings, units)}
        unit={unitLabel(drawnMoney("0", units).unit)}
        width={width}
        legend={{ level: "Opening cash", closing: "Closing cash", gap: "Gap" }}
      />
    </div>
  );
}

function drawnCell(exact: string, units: string) {
  const money = drawnMoney(exact, units);
  return displayNumber(money.exact, money.unit, "table");
}

function CashTable({
  readings,
  units,
  selection,
  source,
}: {
  readings: CashReading[];
  units: string;
  selection: ForecastSelection;
  source?: ForecastSource;
}) {
  return (
    <div className="min-w-0 overflow-x-auto">
      <table className="w-full border-collapse text-small">
        <caption className="sr-only">Sources and uses table</caption>
        <thead>
          <tr className="text-left text-caption text-text-small-strong">
            <th scope="col" className="py-2">
              Measure
            </th>
            <th scope="col" className="px-2 py-2 text-right">
              Amount
            </th>
            {source && (
              <th scope="col">
                <span className="sr-only">Sources</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {readings.map(({ line, exact, amount, gap }) => {
            const exactTitle = exact ? (units ? `${exact} ${units}` : exact) : undefined;
            return (
              <tr key={line.label} className="border-t border-border-hairline">
                <th scope="row" className="py-2 text-left font-medium">
                  {line.label}
                </th>
                <td
                  className="px-2 py-2 text-right font-mono tabular-nums whitespace-nowrap"
                  title={gap || exactTitle}
                  aria-label={gap ? `${exact ? drawnCell(exact, units) : "–"} ${gap}` : undefined}
                >
                  {exact
                    ? drawnCell(amount ? decimalText(amount.n, amount.places) : exact, units)
                    : "–"}
                </td>
                {source && <td>{source(line.label, { ...selection, row: line.label })}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** An opening-to-closing view of one published case and forecast year. */
export function SourcesAndUses({
  model,
  group,
  caseName,
  units,
  source,
}: {
  model: unknown;
  group: string | undefined;
  caseName: string | undefined;
  units?: string;
  source?: ForecastSource;
}) {
  const [yearKey, setYear] = useState("");
  const [view, setView] = useState("chart");
  const cashflow = record(record(model).cashflow);
  const reportingUnit = units || word(cashflow.units);
  const years = cashYears(cashflow, group);
  const year = years.find(([key]) => String(key) === yearKey) ?? years.at(-1);
  const choice = year?.[1].length === 1 ? year[1][0] : undefined;
  const column = choice?.grid.columns[choice.index];
  const label = year ? periodLabel(`FY${String(year[0])}E`) : "";
  const readings = choice
    ? CASH_LINES.map((line) => cashReading(choice.grid, choice.index, line))
    : [];
  const selection: ForecastSelection = {
    case: caseName,
    rawGroup: group,
    period: column?.label,
    periodStart: column?.start || undefined,
    periodEnd: column?.end || undefined,
  };
  const heading = caseName && label ? `${caseName} · ${label}` : caseName;
  const trace =
    view === "chart" && choice
      ? source?.(TITLE, { ...selection, rows: CASH_LINES.map(({ label }) => label) })
      : undefined;
  const segments = years.map(([key]) => ({
    key: String(key),
    label: periodLabel(`FY${String(key)}E`),
  }));
  const yr = { current: String(year?.[0] ?? ""), onSelect: setYear, segments };
  const vw = { label: "Sources and uses view", segments: VIEWS, current: view, onSelect: setView };
  return (
    <Tile
      span={5}
      label={TITLE}
      title={TITLE}
      kicker={[
        heading,
        "Calculated model",
        unitLabel(drawnMoney("0", reportingUnit).unit) || "Units not recorded",
      ]
        .filter(Boolean)
        .join(" · ")}
      trace={trace}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2 empty:hidden [&_button]:px-2">
        {years.length > 1 && <Segmented label="Sources and uses year" {...yr} />}
        {choice && <Segmented {...vw} />}
      </div>
      {!year ? (
        <GapNote>The model publishes no forecast year for this case.</GapNote>
      ) : !choice ? (
        <GapNote>The model publishes more than one column for this case and year.</GapNote>
      ) : view === "table" ? (
        <CashTable
          readings={readings}
          units={reportingUnit}
          selection={selection}
          source={source}
        />
      ) : readings.some(({ amount }) => amount !== null) ? (
        <CashChart readings={readings} units={reportingUnit} />
      ) : (
        <GapNote>The model publishes no cash movements for this year.</GapNote>
      )}
    </Tile>
  );
}
