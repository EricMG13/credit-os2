// Forward Scenario & Sensitivity engine powered 100% by evaluateModel (no hardcoded tax rate
// and no parallel fake projection). Evaluates Best/Base/Worst outcomes, 5 stress presets, and a
// memoizable 1-way Tornado over exit Net leverage, cumulative FCF, minimum cash, and exit cover.
import type {
  CaseAssumptions,
  DriverId,
  ForecastEngineSpec,
  ModelAssumptionsState,
  SnapshotPayload,
} from "../types";
import {
  add,
  compare,
  div38HalfEven,
  groupedHalfUp,
  max,
  min,
  mul,
  parseBigDecimal,
  sub,
  toNumber,
  type BigDecimal,
} from "./bigDecimal";
import {
  cellKey,
  chartColumns,
  clampDriverDelta,
  DEFAULT_CASE_ASSUMPTIONS,
  DRIVER_IDS,
  evaluateModel,
  findModelRow,
  materializeCase,
  metricsFor,
  parseFigure,
  plainLabel,
  readCaseMatrix,
  type EvaluatedModel,
} from "./modelEngine";

type Model = SnapshotPayload["model"];
type Kpis = SnapshotPayload["kpis"];
type Basis = ForecastEngineSpec["ebitda_basis"];
type DecimalFigure = BigDecimal | null;
const ZERO = parseBigDecimal(0);
const abs = (value: BigDecimal): BigDecimal =>
  value.coef < 0n ? { coef: -value.coef, exp: value.exp } : value;
const asNumber = (value: DecimalFigure): number | null => {
  if (value === null) return null;
  const number = toNumber(value);
  return Number.isFinite(number) ? number : null;
};

export type ScenarioMetricKey = "netLevExit" | "cumFcf" | "minCash" | "intCovExit";
export type TornadoDriverKey =
  "revenueGrowthPp" | "ebitdaMarginPp" | "interestRateBps" | "capexPctRevenuePp";
export type TornadoIntensity = 0.5 | 1 | 1.5;

export const BEST_CASE_DELTAS: Readonly<Record<TornadoDriverKey, number>> = {
  revenueGrowthPp: 2.5,
  ebitdaMarginPp: 1.0,
  capexPctRevenuePp: -0.3,
  interestRateBps: -50,
};

export const BEST_CASE_DISCLOSURE =
  "Illustrative upside: Base +2.5pp revenue growth, +1.0pp EBITDA margin, −0.3pp capex, −50bps rate.";

export type ScenarioPresetId =
  "energy-spike" | "rate-hike" | "demand-recession" | "margin-compression" | "capex-surge";

export interface ScenarioPreset {
  id: ScenarioPresetId;
  label: string;
  summary: string;
  deltas: Readonly<Partial<Record<TornadoDriverKey, number>>>;
}

export const SCENARIO_PRESETS: readonly ScenarioPreset[] = [
  {
    id: "energy-spike",
    label: "Energy price spike",
    summary: "−3.0pp margin · +50bps rate",
    deltas: { ebitdaMarginPp: -3, interestRateBps: 50 },
  },
  {
    id: "rate-hike",
    label: "Rate hike +200bps",
    summary: "+200bps rate",
    deltas: { interestRateBps: 200 },
  },
  {
    id: "demand-recession",
    label: "Demand recession",
    summary: "−5.0pp rev growth · −2.0pp margin",
    deltas: { revenueGrowthPp: -5, ebitdaMarginPp: -2 },
  },
  {
    id: "margin-compression",
    label: "Margin compression",
    summary: "−2.5pp margin",
    deltas: { ebitdaMarginPp: -2.5 },
  },
  {
    id: "capex-surge",
    label: "Capex surge",
    summary: "+2.0pp capex",
    deltas: { capexPctRevenuePp: 2 },
  },
];

export interface ScenarioMetricMeta {
  key: ScenarioMetricKey;
  label: string;
  lowerIsBetter: boolean;
  directional: boolean;
  unit: "x" | "money";
}

export const SCENARIO_METRICS: Readonly<Record<ScenarioMetricKey, ScenarioMetricMeta>> = {
  netLevExit: {
    key: "netLevExit",
    label: "Exit Net leverage",
    lowerIsBetter: true,
    directional: true,
    unit: "x",
  },
  cumFcf: {
    key: "cumFcf",
    label: "Cum. FCF",
    lowerIsBetter: false,
    directional: true,
    unit: "money",
  },
  minCash: {
    key: "minCash",
    label: "Min cash",
    lowerIsBetter: false,
    directional: false,
    unit: "money",
  },
  intCovExit: {
    key: "intCovExit",
    label: "Exit Interest cover",
    lowerIsBetter: false,
    directional: true,
    unit: "x",
  },
};

export interface ScenarioCaseOutcome<T = number> {
  netLevByYear: readonly (T | null)[];
  netLevExit: T | null;
  cumFcf: T | null;
  minCash: T | null;
  intCovExit: T | null;
}

export interface TornadoBar<T = number> {
  driver: TornadoDriverKey;
  label: string;
  swingLabel: string;
  low: T | null;
  high: T | null;
  clampedLow?: boolean;
  clampedHigh?: boolean;
}

export interface TornadoResult {
  metric: ScenarioMetricKey;
  base: number | null;
  bars: readonly TornadoBar[];
  read: string;
}

interface TornadoEvaluation {
  intensity: TornadoIntensity;
  forMetric: (metric: ScenarioMetricKey) => TornadoResult;
}

export interface ScenarioLens {
  ebitdaBasis: Basis;
  basisLabel: string;
  bestDisclosure: string;
  years: readonly { periodId: string; label: string; compactLabel: string }[];
  best: ScenarioCaseOutcome;
  base: ScenarioCaseOutcome;
  worst: ScenarioCaseOutcome | null;
  eligibleDrivers: readonly TornadoDriverKey[];
  computeTornado: (intensity: TornadoIntensity) => TornadoEvaluation;
}

const BEST_CASE_SPECS: readonly {
  key: TornadoDriverKey;
  label: string;
  unit: "pp" | "bps";
}[] = [
  { key: "revenueGrowthPp", label: "revenue growth", unit: "pp" },
  { key: "ebitdaMarginPp", label: "EBITDA margin", unit: "pp" },
  { key: "capexPctRevenuePp", label: "capex", unit: "pp" },
  { key: "interestRateBps", label: "rate", unit: "bps" },
];

function formatBestDelta(value: number, unit: "pp" | "bps"): string {
  const sign = value > 0 ? "+" : "−";
  const abs = Math.abs(value);
  if (unit === "bps") return `${sign}${String(Math.round(abs))}bps`;
  const absStr =
    Math.abs(abs * 10 - Math.round(abs * 10)) < 1e-9
      ? abs.toFixed(1)
      : String(Number(abs.toFixed(4)));
  return `${sign}${absStr}pp`;
}

function buildBestDisclosure(
  effectiveBase: CaseAssumptions,
  bestApplied: { caseAssumptions: CaseAssumptions; clampedDrivers: ReadonlySet<DriverId> },
  eligibleDrivers: readonly TornadoDriverKey[],
  yearCount: number,
): string {
  const eligibleSet = new Set<TornadoDriverKey>(eligibleDrivers);
  const parts: string[] = [];
  let sawAllAtBound = false;
  for (const { key, label, unit } of BEST_CASE_SPECS) {
    if (!eligibleSet.has(key)) continue;
    const nominal = BEST_CASE_DELTAS[key];
    if (!bestApplied.clampedDrivers.has(key)) {
      parts.push(`${formatBestDelta(nominal, unit)} ${label}`);
      continue;
    }
    const before = effectiveBase.deltas[key];
    const after = bestApplied.caseAssumptions.deltas[key];
    const applied = Array.from({ length: yearCount }, (_, i) =>
      Number(((after?.[i] ?? 0) - (before?.[i] ?? 0)).toFixed(4)),
    );
    if (applied.every((d) => Math.abs(d) < 1e-9)) {
      sawAllAtBound = true;
      continue;
    }
    const first = applied[0] ?? 0;
    if (applied.every((d) => Math.abs(d - first) < 1e-9)) {
      parts.push(`${formatBestDelta(first, unit)} ${label} (clipped at bound)`);
    } else {
      const widest = applied.reduce((best, d) => (Math.abs(d) > Math.abs(best) ? d : best), 0);
      parts.push(`up to ${formatBestDelta(widest, unit)} ${label} (clipped at bound)`);
    }
  }
  if (parts.length === 0) {
    return sawAllAtBound
      ? "Illustrative upside: Base (all supplied drivers already at driver bounds)."
      : "Illustrative upside: Base (no supplied forecast drivers move).";
  }
  const joined = `Illustrative upside: Base ${parts.join(", ")}.`;
  return joined === BEST_CASE_DISCLOSURE ? BEST_CASE_DISCLOSURE : joined;
}

const BASIS_LABEL: Record<Basis, string> = {
  adj_ebitda: "Adj. EBITDA",
  structuring_ebitda: "Structuring EBITDA",
  reported_ebitda: "Reported EBITDA",
};

const TORNADO_SWINGS: readonly {
  key: TornadoDriverKey;
  label: string;
  swing: number;
  unit: "pp" | "bps";
}[] = [
  { key: "revenueGrowthPp", label: "Revenue growth", swing: 2.5, unit: "pp" },
  { key: "ebitdaMarginPp", label: "EBITDA margin", swing: 1.5, unit: "pp" },
  { key: "interestRateBps", label: "Interest rate", swing: 100, unit: "bps" },
  { key: "capexPctRevenuePp", label: "Capex % rev", swing: 1.0, unit: "pp" },
];

function applyPresetWithClamped(
  side: CaseAssumptions,
  deltas: Readonly<Partial<Record<DriverId, number>>>,
  yearCount: number,
): { caseAssumptions: CaseAssumptions; clampedDrivers: ReadonlySet<DriverId> } {
  const { all, years } = readCaseMatrix(side, yearCount);
  const clampedDrivers = new Set<DriverId>();
  const clampChecked = (driver: DriverId, raw: number): number => {
    const clamped = clampDriverDelta(driver, raw);
    const rounded = Number(raw.toFixed(4));
    if (Math.abs(clamped - (rounded === 0 ? 0 : rounded)) > 1e-9) {
      clampedDrivers.add(driver);
    }
    return clamped;
  };
  for (const driver of DRIVER_IDS) {
    const change = deltas[driver];
    if (change === undefined || change === 0) continue;
    const bump = (value: number) => toNumber(add(parseBigDecimal(value), parseBigDecimal(change)));
    const baseBefore = all[driver] ?? 0;
    const pins = years[driver];
    const allYearsOverridden =
      pins !== undefined && yearCount > 0 && Object.keys(pins).length >= yearCount;
    all[driver] = allYearsOverridden
      ? clampDriverDelta(driver, bump(baseBefore))
      : clampChecked(driver, bump(baseBefore));
    if (pins !== undefined) {
      const updatedPins: Record<number, number> = {};
      for (const [yrKey, val] of Object.entries(pins)) {
        updatedPins[Number(yrKey)] = clampChecked(driver, bump(val));
      }
      years[driver] = updatedPins;
    }
  }
  return {
    caseAssumptions: materializeCase(all, years, side.cashSweep, yearCount, side.capexMode),
    clampedDrivers,
  };
}

export function applyPresetToCase(
  side: CaseAssumptions,
  deltas: Readonly<Partial<Record<DriverId, number>>>,
  yearCount: number,
): CaseAssumptions {
  return applyPresetWithClamped(side, deltas, yearCount).caseAssumptions;
}

function splitSectionRef(ref: string): [string, string] {
  const sep = ref.indexOf("|");
  return [ref.slice(0, sep), ref.slice(sep + 1)];
}

interface RowHandles {
  netLevRowId: string | null;
  coverRowId: string | null;
  fcfRowId: string | null;
  cashRowId: string | null;
}

function resolveRowHandles(model: Model): RowHandles {
  const { net, cover } = metricsFor(model.forecastEngine.ebitda_basis);
  const [netSection, netLabel] = splitSectionRef(net);
  const [coverSection, coverLabel] = splitSectionRef(cover);
  return {
    netLevRowId: findModelRow(model, netSection, netLabel)?.id ?? null,
    coverRowId: findModelRow(model, coverSection, coverLabel)?.id ?? null,
    fcfRowId: findModelRow(model, "Cash flow", "FCF")?.id ?? null,
    cashRowId: findModelRow(model, "Balance sheet", "Cash")?.id ?? null,
  };
}

function cellValue(
  evaluated: EvaluatedModel,
  rowId: string | null,
  periodId: string,
): DecimalFigure {
  if (rowId === null || periodId === "") return null;
  const cell = evaluated.cells[cellKey(rowId, periodId)];
  if (cell === undefined || cell.value === null) return null;
  return cell.isOverridden ? parseBigDecimal(cell.value) : parseBigDecimal(cell.exactText);
}

function foldMetric(
  values: readonly DecimalFigure[],
  combine: (a: BigDecimal, b: BigDecimal) => BigDecimal,
): DecimalFigure {
  const [first, ...rest] = values;
  if (first == null) return null;
  let result = first;
  for (const value of rest) {
    if (value === null) return null;
    result = combine(result, value);
  }
  return result;
}

function extractOutcome(
  evaluated: EvaluatedModel,
  handles: RowHandles,
  periodIds: readonly string[],
): ScenarioCaseOutcome<BigDecimal> {
  const netLevByYear = periodIds.map((pid) => cellValue(evaluated, handles.netLevRowId, pid));
  const lastPeriodId = periodIds.at(-1) ?? "";
  const fcfValues = periodIds.map((pid) => cellValue(evaluated, handles.fcfRowId, pid));
  const cashValues = periodIds.map((pid) => cellValue(evaluated, handles.cashRowId, pid));
  return {
    netLevByYear,
    netLevExit: netLevByYear.at(-1) ?? null,
    cumFcf: foldMetric(fcfValues, add),
    minCash: foldMetric(cashValues, min),
    intCovExit: cellValue(evaluated, handles.coverRowId, lastPeriodId),
  };
}

const chartOutcome = (outcome: ScenarioCaseOutcome<BigDecimal>): ScenarioCaseOutcome => ({
  netLevByYear: outcome.netLevByYear.map(asNumber),
  netLevExit: asNumber(outcome.netLevExit),
  cumFcf: asNumber(outcome.cumFcf),
  minCash: asNumber(outcome.minCash),
  intCovExit: asNumber(outcome.intCovExit),
});

function eligibleTornadoDrivers(spec: ForecastEngineSpec): TornadoDriverKey[] {
  const years = spec.base_years;
  const hasRev = years.some((y) => parseFigure(y.revenue) !== null);
  const hasMargin = years.some((y) => {
    const rev = parseFigure(y.revenue);
    return parseFigure(y.ebitda) !== null && rev !== null && rev !== 0;
  });
  const hasCapex = years.some((y) => {
    const rev = parseFigure(y.revenue);
    return parseFigure(y.capex) !== null && rev !== null && rev !== 0;
  });
  const hasInterest = years.some((y, idx) => {
    const openingDebt =
      idx === 0 ? parseFigure(spec.anchor_closing_debt) : parseFigure(years[idx - 1]?.closing_debt);
    return parseFigure(y.interest) !== null && openingDebt !== null;
  });
  const flags: Record<TornadoDriverKey, boolean> = {
    revenueGrowthPp: hasRev,
    ebitdaMarginPp: hasMargin,
    interestRateBps: hasInterest,
    capexPctRevenuePp: hasCapex,
  };
  return TORNADO_SWINGS.map((s) => s.key).filter((key) => flags[key]);
}

function formatSwingLabel(swing: number, unit: "pp" | "bps", intensity: TornadoIntensity): string {
  const mag = swing * intensity;
  return unit === "bps" ? `±${String(Math.round(mag))}bps` : `±${String(Number(mag.toFixed(2)))}pp`;
}

function fmtValue(meta: ScenarioMetricMeta, value: BigDecimal): string {
  const body = fmtMag(meta, value);
  return value.coef < 0n && /[1-9]/.test(body) ? `(${body})` : body;
}

function fmtMag(meta: ScenarioMetricMeta, value: BigDecimal): string {
  return meta.unit === "x"
    ? `${groupedHalfUp(value, 2).replaceAll(",", "")}x`
    : groupedHalfUp(value, 1);
}

function skewLabel(downside: BigDecimal, upside: BigDecimal): string {
  const at = (threshold: number) => compare(downside, mul(upside, parseBigDecimal(threshold)));
  if (at(1.5) >= 0) return "markedly downside-skewed";
  if (at(1.15) >= 0) return "modestly downside-skewed";
  if (at(0.67) <= 0) return "markedly upside-skewed";
  return at(0.87) <= 0 ? "modestly upside-skewed" : "roughly symmetric";
}

function concentrationText(
  topSpan: BigDecimal,
  second: TornadoBar<BigDecimal> | undefined,
): string {
  if (second === undefined) return "only eligible driver";
  if (second.low === null || second.high === null) return "alongside another unbounded factor";
  const secondSpan = abs(sub(second.high, second.low));
  if (secondSpan.coef === 0n) return "far wider than any other factor";
  return `${groupedHalfUp(div38HalfEven(topSpan, secondSpan), 1)}× the next-widest factor (${second.label})`;
}

function sortBars(
  bars: readonly TornadoBar<BigDecimal>[],
  base: DecimalFigure,
): TornadoBar<BigDecimal>[] {
  const score = (bar: TornadoBar<BigDecimal>): { broken: number; span: BigDecimal } => {
    if (bar.low !== null && bar.high !== null) {
      return { broken: 0, span: abs(sub(bar.high, bar.low)) };
    }
    const finite = bar.low ?? bar.high;
    const partialSpan = finite !== null && base !== null ? abs(sub(finite, base)) : ZERO;
    return { broken: base !== null ? 1 : 0, span: partialSpan };
  };
  return [...bars].sort((a, b) => {
    const sa = score(a);
    const sb = score(b);
    if (sa.broken !== sb.broken) return sb.broken - sa.broken;
    return compare(sb.span, sa.span);
  });
}

export function buildTornadoRead(
  meta: ScenarioMetricMeta,
  bars: readonly TornadoBar<BigDecimal | number>[],
  base: BigDecimal | number | null,
): string {
  const decimal = (value: BigDecimal | number | null) =>
    typeof value === "number" ? parseBigDecimal(value) : value;
  return buildExactTornadoRead(
    meta,
    bars.map((bar) => ({
      ...bar,
      low: decimal(bar.low),
      high: decimal(bar.high),
    })),
    decimal(base),
  );
}

function buildExactTornadoRead(
  meta: ScenarioMetricMeta,
  bars: readonly TornadoBar<BigDecimal>[],
  base: DecimalFigure,
): string {
  const top = bars[0];
  if (top === undefined) {
    return "No forecast driver preconditions are met in this run to compute sensitivity swings.";
  }
  if (base === null) {
    return "Base outcome is unavailable for this metric; sensitivity comparison requires a non-null baseline figure.";
  }
  if (top.low === null || top.high === null) {
    const cause =
      meta.unit === "x" ? "breaks the ratio denominator" : "produces an unavailable figure";
    return `${top.label} is the widest lever: a ${top.swingLabel} swing ${cause} on one flank, leaving that outcome undefined rather than skewed.`;
  }
  const minEnd = min(top.low, top.high);
  const maxEnd = max(top.low, top.high);
  const span = sub(maxEnd, minEnd);
  if (span.coef === 0n) {
    return `There is no sensitivity across eligible factors for ${meta.label.toLowerCase()}: tested swings leave the outcome at ${fmtValue(meta, base)}.`;
  }
  const concentration = concentrationText(span, bars[1]);
  const isClamped = Boolean(top.clampedLow || top.clampedHigh);
  const neutral = !meta.directional || (meta.unit === "x" && (base.coef < 0n || minEnd.coef < 0n));
  if (neutral) {
    const subject = meta.key === "minCash" ? "minimum cash" : meta.label.toLowerCase();
    const higherDiff = max(ZERO, sub(maxEnd, base));
    const lowerDiff = max(ZERO, sub(base, minEnd));
    const boundNote = isClamped ? " (clipped at a driver bound)" : "";
    return `${top.label} is the widest lever. A ${top.swingLabel} swing moves ${subject} across ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (spread ${fmtMag(meta, span)}), ${concentration}${boundNote}: ${fmtMag(meta, higherDiff)} higher vs ${fmtMag(meta, lowerDiff)} lower around the ${fmtValue(meta, base)} base.`;
  }
  const worseValue = meta.lowerIsBetter ? maxEnd : minEnd;
  const betterValue = meta.lowerIsBetter ? minEnd : maxEnd;
  const downsideAmount = abs(sub(worseValue, base));
  const upsideAmount = abs(sub(betterValue, base));
  const adverseDir = compare(worseValue, base) >= 0 ? "above" : "below";
  const favorableDir = compare(betterValue, base) >= 0 ? "above" : "below";
  if (isClamped) {
    return `${top.label} is the binding lever. A ${top.swingLabel} swing alone moves the outcome ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (${fmtMag(meta, span)}), ${concentration}. The swing was clipped at a driver bound: the adverse case (${fmtValue(meta, worseValue)}) sits ${fmtMag(meta, downsideAmount)} ${adverseDir} the ${fmtValue(meta, base)} base versus ${fmtMag(meta, upsideAmount)} ${favorableDir} on the upside.`;
  }
  return `${top.label} is the binding lever. A ${top.swingLabel} swing alone moves the outcome ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (${fmtMag(meta, span)}), ${concentration}. Risk is ${skewLabel(downsideAmount, upsideAmount)}: the adverse case (${fmtValue(meta, worseValue)}) sits ${fmtMag(meta, downsideAmount)} ${adverseDir} the ${fmtValue(meta, base)} base versus ${fmtMag(meta, upsideAmount)} ${favorableDir} on the upside.`;
}

export function buildScenarioLens(
  model: Model,
  kpis: Kpis,
  assumptions: ModelAssumptionsState,
  manualOverrides: Readonly<Record<string, number>>,
  presetDeltas?: Readonly<Partial<Record<DriverId, number>>>,
): ScenarioLens | null {
  const spec = model.forecastEngine;
  const baseYearCount = spec.base_years.length;
  if (baseYearCount === 0) return null;

  const downYearCount = spec.downside_years.length;
  const effectiveBase = presetDeltas
    ? applyPresetToCase(assumptions.base, presetDeltas, baseYearCount)
    : assumptions.base;
  const effectiveDownside = presetDeltas
    ? applyPresetToCase(assumptions.downside, presetDeltas, downYearCount)
    : assumptions.downside;

  const eligibleDrivers = eligibleTornadoDrivers(spec);
  const eligibleBestDeltas: Partial<Record<DriverId, number>> = {};
  for (const key of eligibleDrivers) {
    eligibleBestDeltas[key] = BEST_CASE_DELTAS[key];
  }
  const bestApplied = applyPresetWithClamped(effectiveBase, eligibleBestDeltas, baseYearCount);

  const baseDownEval = evaluateModel(
    model,
    kpis,
    { base: effectiveBase, downside: effectiveDownside },
    manualOverrides,
  );
  const bestEval = evaluateModel(
    model,
    kpis,
    {
      base: bestApplied.caseAssumptions,
      downside: DEFAULT_CASE_ASSUMPTIONS,
    },
    manualOverrides,
  );

  const baseIdSet = new Set(spec.base_years.map((y) => y.period_id));
  const aligned = chartColumns(model).filter(
    (col) => col.baseId !== "" && baseIdSet.has(col.baseId),
  );
  const basePeriodIds = aligned.map((col) => col.baseId);
  const downPeriodIds = aligned.map((col) => col.downsideId);
  const handles = resolveRowHandles(model);

  const baseOutcome = extractOutcome(baseDownEval, handles, basePeriodIds);
  const bestOutcome = extractOutcome(bestEval, handles, basePeriodIds);
  const worstOutcome =
    downYearCount > 0 ? extractOutcome(baseDownEval, handles, downPeriodIds) : null;

  const bestDisclosure = buildBestDisclosure(
    effectiveBase,
    bestApplied,
    eligibleDrivers,
    baseYearCount,
  );
  const tornadoCache = new Map<TornadoIntensity, TornadoEvaluation>();

  const computeTornado = (intensity: TornadoIntensity): TornadoEvaluation => {
    const cached = tornadoCache.get(intensity);
    if (cached !== undefined) return cached;

    const evaluatedSwings = eligibleDrivers.map((driver) => {
      const def = TORNADO_SWINGS.find((item) => item.key === driver);
      const mag = (def?.swing ?? 0) * intensity;
      const downApplied = applyPresetWithClamped(effectiveBase, { [driver]: -mag }, baseYearCount);
      const upApplied = applyPresetWithClamped(effectiveBase, { [driver]: mag }, baseYearCount);
      const downEval = evaluateModel(
        model,
        kpis,
        {
          base: downApplied.caseAssumptions,
          downside: DEFAULT_CASE_ASSUMPTIONS,
        },
        manualOverrides,
      );
      const upEval = evaluateModel(
        model,
        kpis,
        {
          base: upApplied.caseAssumptions,
          downside: DEFAULT_CASE_ASSUMPTIONS,
        },
        manualOverrides,
      );
      return {
        driver,
        label: def?.label ?? driver,
        swingLabel: formatSwingLabel(def?.swing ?? 0, def?.unit ?? "pp", intensity),
        downOutcome: extractOutcome(downEval, handles, basePeriodIds),
        upOutcome: extractOutcome(upEval, handles, basePeriodIds),
        clampedLow: downApplied.clampedDrivers.has(driver),
        clampedHigh: upApplied.clampedDrivers.has(driver),
      };
    });

    const metricCache = new Map<ScenarioMetricKey, TornadoResult>();
    const forMetric = (metric: ScenarioMetricKey): TornadoResult => {
      const hit = metricCache.get(metric);
      if (hit !== undefined) return hit;
      const base = baseOutcome[metric];
      const bars = sortBars(
        evaluatedSwings.map((swing) => ({
          driver: swing.driver,
          label: swing.label,
          swingLabel: swing.swingLabel,
          low: swing.downOutcome[metric],
          high: swing.upOutcome[metric],
          clampedLow: swing.clampedLow,
          clampedHigh: swing.clampedHigh,
        })),
        base,
      );
      const result: TornadoResult = {
        metric,
        base: asNumber(base),
        bars: bars.map((bar) => ({ ...bar, low: asNumber(bar.low), high: asNumber(bar.high) })),
        read: buildTornadoRead(SCENARIO_METRICS[metric], bars, base),
      };
      metricCache.set(metric, result);
      return result;
    };

    const evaluation: TornadoEvaluation = { intensity, forMetric };
    tornadoCache.set(intensity, evaluation);
    return evaluation;
  };

  return {
    ebitdaBasis: spec.ebitda_basis,
    basisLabel: BASIS_LABEL[spec.ebitda_basis],
    bestDisclosure,
    years: aligned.map((col) => ({
      periodId: col.period.id,
      label: plainLabel(col.period.label),
      compactLabel: plainLabel(col.period.compactLabel),
    })),
    best: chartOutcome(bestOutcome),
    base: chartOutcome(baseOutcome),
    worst: worstOutcome === null ? null : chartOutcome(worstOutcome),
    eligibleDrivers,
    computeTornado,
  };
}
