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

export interface ScenarioCaseOutcome {
  netLevByYear: readonly (number | null)[];
  netLevExit: number | null;
  cumFcf: number | null;
  minCash: number | null;
  intCovExit: number | null;
}

export interface TornadoBar {
  driver: TornadoDriverKey;
  label: string;
  swingLabel: string;
  low: number | null;
  high: number | null;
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
    const add = deltas[driver];
    if (add === undefined || add === 0) continue;
    const baseBefore = all[driver] ?? 0;
    const pins = years[driver];
    const allYearsOverridden =
      pins !== undefined && yearCount > 0 && Object.keys(pins).length >= yearCount;
    all[driver] = allYearsOverridden
      ? clampDriverDelta(driver, baseBefore + add)
      : clampChecked(driver, baseBefore + add);
    if (pins !== undefined) {
      const updatedPins: Record<number, number> = {};
      for (const [yrKey, val] of Object.entries(pins)) {
        updatedPins[Number(yrKey)] = clampChecked(driver, val + add);
      }
      years[driver] = updatedPins;
    }
  }
  return {
    caseAssumptions: materializeCase(all, years, side.cashSweep, yearCount),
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
): number | null {
  if (rowId === null || periodId === "") return null;
  return evaluated.cells[cellKey(rowId, periodId)]?.value ?? null;
}

function extractOutcome(
  evaluated: EvaluatedModel,
  handles: RowHandles,
  periodIds: readonly string[],
): ScenarioCaseOutcome {
  const netLevByYear = periodIds.map((pid) => cellValue(evaluated, handles.netLevRowId, pid));
  const lastPeriodId = periodIds.at(-1) ?? "";
  const fcfValues = periodIds.map((pid) => cellValue(evaluated, handles.fcfRowId, pid));
  const cumFcf =
    periodIds.length > 0 && fcfValues.every((v): v is number => v !== null)
      ? fcfValues.reduce((sum, v) => sum + v, 0)
      : null;
  const cashValues = periodIds.map((pid) => cellValue(evaluated, handles.cashRowId, pid));
  const minCash =
    periodIds.length > 0 && cashValues.every((v): v is number => v !== null)
      ? Math.min(...cashValues)
      : null;
  return {
    netLevByYear,
    netLevExit: netLevByYear.at(-1) ?? null,
    cumFcf,
    minCash,
    intCovExit: cellValue(evaluated, handles.coverRowId, lastPeriodId),
  };
}

function outcomeMetric(outcome: ScenarioCaseOutcome, metric: ScenarioMetricKey): number | null {
  switch (metric) {
    case "netLevExit":
      return outcome.netLevExit;
    case "cumFcf":
      return outcome.cumFcf;
    case "minCash":
      return outcome.minCash;
    case "intCovExit":
      return outcome.intCovExit;
  }
}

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

function fmtValue(meta: ScenarioMetricMeta, value: number): string {
  const abs = Math.abs(value);
  const body =
    meta.unit === "x"
      ? `${abs.toFixed(2)}x`
      : abs.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  return value < 0 && /[1-9]/.test(body) ? `(${body})` : body;
}

function fmtMag(meta: ScenarioMetricMeta, value: number): string {
  const abs = Math.abs(value);
  return meta.unit === "x"
    ? `${abs.toFixed(2)}x`
    : abs.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

function skewLabel(ratio: number): string {
  if (ratio >= 1.5) return "markedly downside-skewed";
  if (ratio >= 1.15) return "modestly downside-skewed";
  if (ratio <= 0.67) return "markedly upside-skewed";
  return ratio <= 0.87 ? "modestly upside-skewed" : "roughly symmetric";
}

function concentrationText(topSpan: number, second: TornadoBar | undefined): string {
  if (topSpan === 0) return "no sensitivity across eligible factors";
  if (second === undefined) return "only eligible driver";
  if (second.low === null || second.high === null) return "alongside another unbounded factor";
  const secondSpan = Math.abs(second.high - second.low);
  if (secondSpan === 0) return "far wider than any other factor";
  return `${(topSpan / secondSpan).toFixed(1)}× the next-widest factor (${second.label})`;
}

function sortBars(bars: readonly TornadoBar[], base: number | null): TornadoBar[] {
  const score = (bar: TornadoBar): { broken: number; span: number } => {
    if (bar.low !== null && bar.high !== null) {
      return { broken: 0, span: Math.abs(bar.high - bar.low) };
    }
    const finite = bar.low ?? bar.high;
    const partialSpan = finite !== null && base !== null ? Math.abs(finite - base) : 0;
    return { broken: base !== null ? 1 : 0, span: partialSpan };
  };
  return [...bars].sort((a, b) => {
    const sa = score(a);
    const sb = score(b);
    if (sa.broken !== sb.broken) return sb.broken - sa.broken;
    return sb.span - sa.span;
  });
}

export function buildTornadoRead(
  meta: ScenarioMetricMeta,
  bars: readonly TornadoBar[],
  base: number | null,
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
  const minEnd = Math.min(top.low, top.high);
  const maxEnd = Math.max(top.low, top.high);
  const span = maxEnd - minEnd;
  if (span === 0) {
    return `There is no sensitivity across eligible factors for ${meta.label.toLowerCase()}: tested swings leave the outcome at ${fmtValue(meta, base)}.`;
  }
  const concentration = concentrationText(span, bars[1]);
  const isClamped = Boolean(top.clampedLow || top.clampedHigh);
  const neutral =
    !meta.directional || (meta.unit === "x" && (base < 0 || minEnd < 0 || maxEnd < 0));
  if (neutral) {
    const subject = meta.key === "minCash" ? "minimum cash" : meta.label.toLowerCase();
    const higherDiff = Math.max(0, maxEnd - base);
    const lowerDiff = Math.max(0, base - minEnd);
    const boundNote = isClamped ? " (clipped at a driver bound)" : "";
    return `${top.label} is the widest lever. A ${top.swingLabel} swing moves ${subject} across ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (spread ${fmtMag(meta, span)}), ${concentration}${boundNote}: ${fmtMag(meta, higherDiff)} higher vs ${fmtMag(meta, lowerDiff)} lower around the ${fmtValue(meta, base)} base.`;
  }
  const worseValue = meta.lowerIsBetter ? maxEnd : minEnd;
  const betterValue = meta.lowerIsBetter ? minEnd : maxEnd;
  const downsideAmount = Math.abs(worseValue - base);
  const upsideAmount = Math.abs(betterValue - base);
  const ratio =
    upsideAmount === 0
      ? downsideAmount === 0
        ? 1
        : Number.POSITIVE_INFINITY
      : downsideAmount / upsideAmount;
  const adverseDir = worseValue >= base ? "above" : "below";
  const favorableDir = betterValue >= base ? "above" : "below";
  if (isClamped) {
    return `${top.label} is the binding lever. A ${top.swingLabel} swing alone moves the outcome ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (${fmtMag(meta, span)}), ${concentration}. The swing was clipped at a driver bound: the adverse case (${fmtValue(meta, worseValue)}) sits ${fmtMag(meta, downsideAmount)} ${adverseDir} the ${fmtValue(meta, base)} base versus ${fmtMag(meta, upsideAmount)} ${favorableDir} on the upside.`;
  }
  return `${top.label} is the binding lever. A ${top.swingLabel} swing alone moves the outcome ${fmtValue(meta, minEnd)}–${fmtValue(meta, maxEnd)} (${fmtMag(meta, span)}), ${concentration}. Risk is ${skewLabel(ratio)}: the adverse case (${fmtValue(meta, worseValue)}) sits ${fmtMag(meta, downsideAmount)} ${adverseDir} the ${fmtValue(meta, base)} base versus ${fmtMag(meta, upsideAmount)} ${favorableDir} on the upside.`;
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
      const base = outcomeMetric(baseOutcome, metric);
      const bars = sortBars(
        evaluatedSwings.map((swing) => ({
          driver: swing.driver,
          label: swing.label,
          swingLabel: swing.swingLabel,
          low: outcomeMetric(swing.downOutcome, metric),
          high: outcomeMetric(swing.upOutcome, metric),
          clampedLow: swing.clampedLow,
          clampedHigh: swing.clampedHigh,
        })),
        base,
      );
      const result: TornadoResult = {
        metric,
        base,
        bars,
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
    best: bestOutcome,
    base: baseOutcome,
    worst: worstOutcome,
    eligibleDrivers,
    computeTornado,
  };
}
