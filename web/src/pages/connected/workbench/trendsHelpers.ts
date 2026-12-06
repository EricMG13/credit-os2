import { dec, roundedRatio, stats } from "../coverage/coverageMath";
import { plainDecimal } from "../report/forecastDrivers";
import type { QueryRow } from "./workbenchTypes";

export const periodLabel = (period: string) => period.split(":")[1] ?? period;
const quarter = (period: string) =>
  Number(periodLabel(period).slice(0, 4)) * 4 + Number(periodLabel(period)[6]);
type Scale = (value: number) => number;
export function trendPath(periods: string[], values: (string | null)[], x: Scale, y: Scale) {
  return periods
    .flatMap((period, i) => {
      const value = values[i],
        prev = periods[i - 1];
      if (value == null) return [];
      const step = period.startsWith("FY:") ? 4 : 1;
      const adjacent = prev && values[i - 1] != null && quarter(period) - quarter(prev) === step;
      return `${adjacent ? "L" : "M"} ${String(x(i))} ${String(y(Number(value)))}`;
    })
    .join(" ");
}

export const datedRatios = (row: QueryRow) => row.ratios ?? row.cp1?.ratios ?? {};
export function seriesDecimal(text: string) {
  const n = Number(text.replaceAll(",", ""));
  if (!Number.isFinite(n)) return null;
  if (n === 0 && /^[+-]?0*(?:\.0*)?e[+-]?\d+$/i.test(text)) return "0";
  const sign = text.startsWith("-") ? "-" : "";
  const mantissa = text
    .replace(/^[+-]/, "")
    .replace(/^\./, "0.")
    .replace(/\.(?=e)/i, "");
  return dec(plainDecimal(sign + mantissa));
}
function observation(row: QueryRow, metric: string, period: string) {
  const cell = datedRatios(row)[period]?.[metric];
  if (!cell?.unit || cell.value === null) return;
  const key = cell.cohort_key;
  if (key?.length !== 5 || !key.every((part) => part?.trim())) return;
  if (key.slice(0, 2).join(":") !== period) return;
  const value = seriesDecimal(cell.value);
  if (value === null) return;
  const operand = { ...cell, period, metric, issuerKey: row.key };
  return { row, key: JSON.stringify(key.slice(2)), value, operand };
}

// Calculate the index at the same two-place precision as the series service.
function scaled(value: string, anchor: string, percent: boolean) {
  const places = Math.max(...[value, anchor].map((v) => v.split(".")[1]?.length ?? 0));
  const integer = (v: string) =>
    BigInt(v.replace(".", "") + "0".repeat(places - (v.split(".")[1]?.length ?? 0)));
  const denominator = integer(anchor);
  const numerator = integer(value) - (percent ? denominator : 0n);
  return roundedRatio(100n * numerator, denominator, 2);
}

export function trendCohort(
  rows: readonly QueryRow[],
  metric: string,
  period: string,
  anchor?: string | null,
  percent = false,
) {
  const cells = rows
    .map((row) => observation(row, metric, period))
    .filter((cell) => cell !== undefined);
  if (new Set(cells.map((cell) => cell.key)).size !== 1) return;
  const eligible = cells.flatMap((cell) => {
    if (!anchor) return [{ value: cell.value, operands: [cell.operand] }];
    const base = observation(cell.row, metric, anchor);
    if (!base || base.key !== cell.key || base.value === "0" || base.value.startsWith("-"))
      return [];
    const value = scaled(cell.value, base.value, percent);
    return [{ value, operands: [cell.operand, base.operand] }];
  });
  const bucket = stats(eligible.map((e) => e.value));
  const operands = eligible.flatMap((e) => e.operands);
  return { bucket, operands, count: eligible.length, unit: cells[0]?.operand.unit };
}
