import { readDecimal } from "@/utils/decimalText";
import { displayNumber, type NumberContext } from "@/utils/displayNumber";
import { dec, roundedRatio, stats } from "../coverage/coverageMath";
import { plainDecimal } from "../report/forecastDrivers";
import type { QueryRow, SeriesPayload } from "./workbenchTypes";

const PERIOD_BODY = /^(\d{4})(?:(E?)-Q([1-4])(E?)|(E?))$/;
const PREFIX_RANK: Record<string, number> = {
  FY: 0,
  LTM: 1,
  TTM: 1,
  "9M": 2,
  H2: 3,
  H1: 3,
  "6M": 3,
  "3M": 4,
  FQ: 5,
};

const parseBody = (body: string) => {
  const m = PERIOD_BODY.exec(body);
  return m ? { year: m[1] ?? "", q: m[3] ?? "", est: m[2] || m[4] || m[5] || "" } : null;
};

export function compactPeriodLabel(period: string, allPeriods: readonly string[] = []): string {
  const [kind = "", body] = period.split(":");
  if (!body) return period;
  const p = parseBody(body);
  if (!p) return kind === "FY" || kind === "FQ" ? body : `${kind} ${body}`;
  const yy = `${p.year.slice(2)}${p.est}`;
  if (kind === "FY") {
    const sameYear = (other: string) => {
      if (other === period || !other.startsWith("FY:")) return false;
      const o = parseBody(other.slice(3));
      return o?.year === p.year && o.est === p.est;
    };
    return `FY${yy}${p.q && allPeriods.some(sameYear) ? ` · Q${p.q}` : ""}`;
  }
  if (kind === "FQ") return p.q ? `Q${p.q}-${yy}` : body;
  const prefix = kind === "TTM" ? "LTM" : kind;
  return p.q ? `${prefix} Q${p.q}-${yy}` : `${prefix} ${yy}`;
}

export function formatPercentChange(value: string, context: NumberContext = "inline"): string {
  const plain = plainDecimal(value.trim());
  const plus = context === "inline" && (readDecimal(plain)?.n ?? 0n) > 0n && !plain.startsWith("+");
  return displayNumber(plus ? `+${plain}` : plain, "%", context);
}

export function formatTrendValue(
  value: string,
  unit: string | null | undefined,
  transform: string,
  context: NumberContext = "table",
): string {
  if (transform === "pct_change") return formatPercentChange(value, context);
  const indexed = transform === "indexed_100" || transform === "indexed";
  return displayNumber(plainDecimal(value.trim()), indexed ? "Index" : unit, context);
}

const quarter = (period: string) => {
  const body = period.split(":")[1] ?? period;
  const parsed = parseBody(body);
  if (parsed) return Number(parsed.year) * 4 + Number(parsed.q || 4);
  return Number(body.slice(0, 4)) * 4 + Number(body[6]);
};

export const forecastPoint = (period: string) =>
  period.startsWith("FY:") && parseBody(period.slice(3))?.est === "E";

export function comparePeriods(a: string, b: string) {
  const qa = quarter(a);
  const qb = quarter(b);
  if (Number.isFinite(qa) && Number.isFinite(qb) && qa !== qb) return qa - qb;
  const fa = Number(forecastPoint(a));
  const fb = Number(forecastPoint(b));
  if (fa !== fb) return fa - fb;
  const ra = PREFIX_RANK[a.split(":")[0] ?? ""] ?? 6;
  const rb = PREFIX_RANK[b.split(":")[0] ?? ""] ?? 6;
  if (ra !== rb) return ra - rb;
  return a < b ? -1 : a > b ? 1 : 0;
}

export function missingForecast(
  metrics: string[],
  periods: string[],
  series: SeriesPayload["series"],
) {
  const supplied = new Set(
    series
      .filter((line) =>
        periods.some((period, i) => forecastPoint(period) && line.rawValues[i] != null),
      )
      .map((line) => line.metric),
  );
  return metrics.filter((metric) => !supplied.has(metric));
}

export function forecastBoundary(
  periods: string[],
  lines: { values: (string | null)[] }[],
  bands: ReadonlyMap<string, unknown>,
) {
  const starts = new Set<number>();
  let lastActual = -1;
  for (const { values } of lines) {
    const start = periods.findIndex((period, i) => forecastPoint(period) && values[i] != null);
    if (start >= 0) starts.add(start);
    for (const [i, period] of periods.entries()) {
      if (!forecastPoint(period) && (values[i] != null || bands.has(period))) {
        lastActual = Math.max(lastActual, i);
      }
    }
  }
  const [start = -1] = starts;
  return starts.size === 1 && start > lastActual ? start : -1;
}

function adjacent(prev: string, curr: string) {
  const diff = quarter(curr) - quarter(prev);
  if (prev.startsWith("LTM:") || curr.startsWith("LTM:")) return diff >= 1 && diff <= 4;
  if (curr.startsWith("FY:") || curr.startsWith("9M:")) return diff === 4;
  return diff === 1;
}

type Scale = (value: number) => number;
export function trendPaths(
  periods: string[],
  values: (string | null)[],
  x: Scale,
  y: Scale,
  showForecast: boolean,
) {
  const actual: string[] = [];
  const projected: string[] = [];
  let previous: { period: string; i: number; coords: string; forecast: boolean } | undefined;
  for (const [i, period] of periods.entries()) {
    const value = values[i];
    if (value == null) continue;
    const forecast = showForecast && forecastPoint(period);
    const coords = `${String(x(i))} ${String(y(Number(value)))}`;
    const path = forecast ? projected : actual;
    let connected = false;
    if (previous && adjacent(previous.period, period)) {
      // An adjacent FY may also have an unused actual/forecast slot in the shared domain.
      connected = previous.forecast === forecast && (showForecast || previous.i === i - 1);
      if (forecast && !previous.forecast) {
        projected.push("M " + previous.coords);
        connected = true;
      }
    }
    path.push((connected ? "L " : "M ") + coords);
    previous = { period, i, coords, forecast };
  }
  return { actual: actual.join(" "), projected: projected.join(" ") };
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
