// The analyst's Base and Downside what-if over the run's Model. Every change is applied as a
// difference on the baseline figure, so an untouched cell keeps its written text exactly. The year
// rule is the forward model's (owners/cp2g.py `_year`): revenue compounds, EBITDA, capex and cash
// taxes with working capital are shares of revenue, and interest is charged on opening debt.
// Outflows are worked as positive amounts and written back with the handoff's own sign (CS-R3).
// Ratios follow CS-R7 and never mix EBITDA bases (CS-R8). Published text and the numeric
// interfaces for charting and editing are retained at the boundary.

import type {
  CaseAssumptions,
  DriverId,
  ForecastEngineSpec,
  ForecastYearBaseline,
  KpiModelRef,
  ModelAssumptionsState,
  ModelCell,
  ModelPeriod,
  ModelRow,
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
  quantizeHalfEven,
  runwayPeriod,
  sub,
  toExactString,
  toNumber,
  type BigDecimal,
} from "./bigDecimal";

type Model = SnapshotPayload["model"];
type Kpis = SnapshotPayload["kpis"];
type Basis = ForecastEngineSpec["ebitda_basis"];
type CaseId = "base" | "downside";
type Figure = number | null;
type DecimalFigure = BigDecimal | null;

const ZERO = parseBigDecimal(0);
const ONE = parseBigDecimal(1);
const HUNDRED = parseBigDecimal(100);
const BASIS_POINTS = parseBigDecimal(10_000);
const MAX_FINITE = parseBigDecimal(Number.MAX_VALUE);
const negate = (x: BigDecimal): BigDecimal => ({ coef: -x.coef, exp: x.exp });
const abs = (x: BigDecimal): BigDecimal => (x.coef < 0n ? negate(x) : x);
const signed = (x: BigDecimal, sign: number) => (sign < 0 ? negate(x) : x);
const asNumber = (x: DecimalFigure): Figure => (x === null ? null : toNumber(x));

function cleanNumericDelta(value: number): number {
  // Compounding sub-display numeric noise can exhaust the decimal exponent.
  return Math.abs(value) < 1e-12 ? 0 : value;
}

function readFigure(written: number): BigDecimal;
function readFigure(written: string | null | undefined): DecimalFigure;
function readFigure(written: number | string | null | undefined): DecimalFigure {
  if (typeof written === "number") return parseBigDecimal(cleanNumericDelta(written));
  const value = parseBigDecimal(written);
  if (value === null) return null;
  // Keep the legacy wire range for finite figures. Exponent checks avoid expanding tiny inputs.
  const order = abs(value).coef.toString().length - 1 + value.exp;
  if (value.coef === 0n || order < -324) return ZERO;
  if (order > 308 || (order === 308 && compare(abs(value), MAX_FINITE) > 0)) return null;
  return value;
}

export const DRIVER_IDS: readonly DriverId[] = [
  "revenueGrowthPp",
  "ebitdaMarginPp",
  "capexPctRevenuePp",
  "capexAmount",
  "taxWcPp",
  "cashTaxPct",
  "workingCapitalPct",
  "interestRateBps",
  "distributions",
  "acquisitions",
  "debtRepayment",
];

export const DRIVER_BOUNDS: Readonly<Record<DriverId, { min: number; max: number; step: number }>> =
  {
    revenueGrowthPp: { min: -25, max: 25, step: 0.5 },
    ebitdaMarginPp: { min: -15, max: 15, step: 0.25 },
    capexPctRevenuePp: { min: -10, max: 15, step: 0.25 },
    capexAmount: { min: -500, max: 500, step: 5 },
    taxWcPp: { min: -20, max: 20, step: 0.5 },
    cashTaxPct: { min: -20, max: 20, step: 0.5 },
    workingCapitalPct: { min: -20, max: 20, step: 0.5 },
    interestRateBps: { min: -300, max: 500, step: 25 },
    distributions: { min: -500, max: 500, step: 5 },
    acquisitions: { min: -500, max: 500, step: 5 },
    debtRepayment: { min: -1000, max: 1000, step: 10 },
  };

export const DEFAULT_CASE_ASSUMPTIONS: CaseAssumptions = { deltas: {}, cashSweep: false };

export const DEFAULT_MODEL_ASSUMPTIONS: ModelAssumptionsState = {
  base: DEFAULT_CASE_ASSUMPTIONS,
  downside: DEFAULT_CASE_ASSUMPTIONS,
};

export interface CaseMatrix {
  all: Partial<Record<DriverId, number>>;
  years: Partial<Record<DriverId, Record<number, number>>>;
}

export function clampDriverDelta(driver: DriverId, value: number): number {
  if (!Number.isFinite(value)) {
    throw new RangeError(`The ${driver} delta is not finite.`);
  }
  const { min, max } = DRIVER_BOUNDS[driver];
  const clamped = Math.min(max, Math.max(min, value));
  return cleanZero(Number(clamped.toFixed(4)));
}

export function readCaseMatrix(side: CaseAssumptions, yearCount: number): CaseMatrix {
  const all: Partial<Record<DriverId, number>> = {};
  const years: Partial<Record<DriverId, Record<number, number>>> = {};
  if (side.allDeltas !== undefined || side.yearOverrides !== undefined) {
    for (const driver of DRIVER_IDS) {
      const allVal = side.allDeltas?.[driver];
      if (typeof allVal === "number" && Number.isFinite(allVal)) {
        all[driver] = cleanNumericDelta(allVal);
      }
      const yrMap = side.yearOverrides?.[driver];
      if (yrMap !== undefined) {
        const kept: Record<number, number> = {};
        for (const [key, val] of Object.entries(yrMap)) {
          if (!/^(?:0|[1-9]\d{0,2})$/.test(key)) continue;
          const idx = Number(key);
          if (idx >= 0 && idx < yearCount && typeof val === "number" && Number.isFinite(val)) {
            kept[idx] = cleanNumericDelta(val);
          }
        }
        if (Object.keys(kept).length > 0) years[driver] = kept;
      }
    }
    return { all, years };
  }
  for (const driver of DRIVER_IDS) {
    const list = side.deltas[driver];
    if (list === undefined || list.length === 0) continue;
    const padded = Array.from({ length: yearCount }, (_, i) => {
      const raw = list[i];
      return typeof raw === "number" && Number.isFinite(raw) ? cleanNumericDelta(raw) : 0;
    });
    const first = padded[0] ?? 0;
    if (yearCount > 0 && first !== 0 && padded.every((v) => v === first)) {
      all[driver] = first;
    } else {
      const kept: Record<number, number> = {};
      padded.forEach((v, i) => {
        if (v !== 0) kept[i] = v;
      });
      if (Object.keys(kept).length > 0) years[driver] = kept;
    }
  }
  return { all, years };
}

export function materializeCase(
  all: Readonly<Partial<Record<DriverId, number>>>,
  years: Readonly<Partial<Record<DriverId, Readonly<Record<number, number>>>>>,
  cashSweep: boolean,
  yearCount: number,
  capexMode?: CaseAssumptions["capexMode"],
): CaseAssumptions {
  const cleanAll: Partial<Record<DriverId, number>> = {};
  const cleanYears: Partial<Record<DriverId, Record<number, number>>> = {};
  const deltas: Partial<Record<DriverId, number[]>> = {};

  for (const driver of DRIVER_IDS) {
    const rawBase = all[driver];
    const baseVal =
      typeof rawBase === "number" && Number.isFinite(rawBase) ? cleanNumericDelta(rawBase) : 0;
    if (baseVal !== 0) cleanAll[driver] = baseVal;

    const rawPins = years[driver];
    const pins: Record<number, number> = {};
    if (rawPins !== undefined) {
      for (const [key, val] of Object.entries(rawPins)) {
        if (!/^(?:0|[1-9]\d{0,2})$/.test(key)) continue;
        const idx = Number(key);
        if (idx < 0 || idx >= yearCount || typeof val !== "number" || !Number.isFinite(val)) {
          continue;
        }
        const pinVal = cleanNumericDelta(val);
        if (pinVal === 0 && baseVal === 0) continue;
        pins[idx] = pinVal;
      }
    }
    const hasPins = Object.keys(pins).length > 0;
    if (hasPins) cleanYears[driver] = pins;
    if (baseVal !== 0 || hasPins) {
      deltas[driver] = Array.from({ length: yearCount }, (_, i) => pins[i] ?? baseVal);
    }
  }

  return {
    deltas,
    ...(Object.keys(cleanAll).length > 0 ? { allDeltas: cleanAll } : {}),
    ...(Object.keys(cleanYears).length > 0 ? { yearOverrides: cleanYears } : {}),
    ...(capexMode === "absolute" ? { capexMode } : {}),
    cashSweep,
  };
}

export function setAllDriverDelta(
  side: CaseAssumptions,
  driver: DriverId,
  value: number,
  yearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(side, yearCount);
  all[driver] = clampDriverDelta(driver, value);
  return materializeCase(all, years, side.cashSweep, yearCount, side.capexMode);
}

export function setYearDriverDelta(
  side: CaseAssumptions,
  driver: DriverId,
  yearIndex: number,
  value: number,
  yearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(side, yearCount);
  if (Number.isInteger(yearIndex) && yearIndex >= 0 && yearIndex < yearCount) {
    years[driver] = { ...(years[driver] ?? {}), [yearIndex]: clampDriverDelta(driver, value) };
  }
  return materializeCase(all, years, side.cashSweep, yearCount, side.capexMode);
}

export function clearYearDriverDelta(
  side: CaseAssumptions,
  driver: DriverId,
  yearIndex: number,
  yearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(side, yearCount);
  const existing = years[driver];
  if (existing !== undefined) {
    years[driver] = Object.fromEntries(
      Object.entries(existing).filter(([key]) => Number(key) !== yearIndex),
    );
  }
  return materializeCase(all, years, side.cashSweep, yearCount, side.capexMode);
}

export function resetAllDriverDelta(
  side: CaseAssumptions,
  driver: DriverId,
  yearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(side, yearCount);
  all[driver] = 0;
  return materializeCase(all, years, side.cashSweep, yearCount, side.capexMode);
}

export function setCapexMode(
  side: CaseAssumptions,
  mode: NonNullable<CaseAssumptions["capexMode"]>,
  yearCount: number,
): CaseAssumptions {
  if ((side.capexMode ?? "percent") === mode) return side;
  const { all, years } = readCaseMatrix(side, yearCount);
  const previous = mode === "absolute" ? "capexPctRevenuePp" : "capexAmount";
  all[previous] = 0;
  years[previous] = {};
  return materializeCase(all, years, side.cashSweep, yearCount, mode);
}

export function copyBaseToDownside(
  base: CaseAssumptions,
  baseYearCount: number,
  downYearCount: number,
  supported: (driver: DriverId) => boolean = () => true,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(base, baseYearCount);
  for (const driver of DRIVER_IDS) {
    if (supported(driver)) continue;
    all[driver] = 0;
    years[driver] = {};
  }
  const capexMode = supported("capexAmount") ? base.capexMode : undefined;
  return materializeCase(all, years, base.cashSweep, downYearCount, capexMode);
}

export function countCaseChanges(side: CaseAssumptions, yearCount: number): number {
  const { all, years } = readCaseMatrix(side, yearCount);
  let count = Number(side.cashSweep) + Number(side.capexMode === "absolute");
  for (const driver of DRIVER_IDS) {
    const baseVal = all[driver] ?? 0;
    if (baseVal !== 0) count += 1;
    const pins = years[driver];
    if (pins !== undefined) {
      for (const pinVal of Object.values(pins)) {
        if (pinVal !== 0 || baseVal !== 0) count += 1;
      }
    }
  }
  return count;
}

export function countModelChanges(
  assumptions: ModelAssumptionsState,
  baseYearCount: number,
  downYearCount: number,
): number {
  return (
    countCaseChanges(assumptions.base, baseYearCount) +
    countCaseChanges(assumptions.downside, downYearCount)
  );
}

export interface EvaluatedCell {
  value: Figure;
  exactText: string | null;
  display: string;
  isOverridden: boolean;
  isScrubbed: boolean;
  traceId: string | null;
  reason: string | null;
}

export interface LeverageChartPoint {
  periodId: string;
  label: string;
  compactLabel: string;
  group: ModelPeriod["group"];
  baseNetLeverage: Figure;
  downsideNetLeverage: Figure;
  baseInterestCover: Figure;
  downsideInterestCover: Figure;
  baseFcf: Figure;
  downsideFcf: Figure;
  ebitdaBasis: Basis;
}

export interface EvaluatedModel {
  cells: Readonly<Record<string, EvaluatedCell>>;
  ebitdaBasis: Basis;
  hasAnyChanges: boolean;
  overrideCount: number;
  liveKpis: Kpis;
  modifiedKpis: ReadonlySet<keyof Kpis>;
  leverageSeries: readonly LeverageChartPoint[];
}

// --- Rows ------------------------------------------------------------------------------------

// A row is named by its section and fixed label, never by position.
type Ref = string;
const IS = (label: string): Ref => `Income statement|${label}`;
const CF = (label: string): Ref => `Cash flow|${label}`;
const BS = (label: string): Ref => `Balance sheet|${label}`;
const CM = (label: string): Ref => `Credit metrics|${label}`;

const REVENUE = IS("Revenue");
const REVENUE_YOY = IS("Revenue YoY");
const ADJ = IS("Adj. EBITDA");
const ADJ_MARGIN = IS("Adj. EBITDA margin");
const ADJ_YOY = IS("Adj. EBITDA YoY");
const ADJ_CF = CF("Adj. EBITDA");
const ADJ_LTM = CM("LTM Adj. EBITDA");
const REPORTED = IS("EBITDA");
const STRUCT = IS("Structuring EBITDA");
const STRUCT_LTM = CM("LTM Structuring EBITDA");
const INTEREST = CF("Cash interest");
const TAX = CF("Cash taxes and working capital, combined");
const CASH_TAX = CF("Cash taxes");
const WORKING_CAPITAL = CF("Change in working capital");
const CFO = CF("CFO");
const CAPEX = CF("Capex and intangibles");
const FCF = CF("FCF");
const ACQUISITIONS = CF("Acquisitions");
const DEBT_ISSUED = CF("Debt issued (repaid)");
const DIVIDENDS = CF("Dividends");
const NET_CASH = CF("Net cash flow");
const CASH = BS("Cash");
const UNDRAWN = BS("Undrawn revolver");
const LIQUIDITY = BS("Liquidity");
const DEBT = BS("Total debt");
const SECURED = BS("Secured debt");
const NET_DEBT = BS("Net debt");
const FCF_TO_DEBT = CM("FCF to debt");
const CAPEX_TO_REVENUE = CM("Capex to revenue");
const SECURED_LEVERAGE = CM("Senior secured leverage");

interface Metrics {
  ltm: Ref;
  total: Ref;
  net: Ref;
  cover: Ref;
}

const ADJ_METRICS: Metrics = {
  ltm: ADJ_LTM,
  total: CM("Total leverage"),
  net: CM("Net leverage"),
  cover: CM("Interest cover"),
};
const STRUCT_METRICS: Metrics = {
  ltm: STRUCT_LTM,
  total: CM("Total leverage on Structuring EBITDA"),
  net: CM("Net leverage on Structuring EBITDA"),
  cover: CM("Interest cover on Structuring EBITDA"),
};

export const metricsFor = (basis: Basis): Metrics =>
  basis === "structuring_ebitda" ? STRUCT_METRICS : ADJ_METRICS;

export function findModelRow(
  model: Model,
  sectionTitle: string,
  rowLabel: string,
): ModelRow | undefined {
  return model.sections
    .find((section) => section.title === sectionTitle)
    ?.rows.find((row) => row.label === rowLabel);
}

// --- Derived rows ----------------------------------------------------------------------------

interface Rule {
  target: Ref;
  operands: readonly Ref[];
  // `{n}` stands for operand n's coordinate.
  text: string;
  // Flows of a quarter or year to date are trailing sums, which one column cannot rebuild.
  annualOnly: boolean;
  // Written on the LTM column only, so never filled elsewhere.
  ltmOnly?: boolean;
  compute: (values: readonly DecimalFigure[]) => DecimalFigure;
  // Amounts move by the change in their operands, keeping what the run wrote on top.
  signs?: readonly number[];
}

const ratio = (top: DecimalFigure, bottom: DecimalFigure): DecimalFigure =>
  top === null || bottom === null || bottom.coef <= 0n ? null : div38HalfEven(top, bottom);

const magnitude = (value: DecimalFigure): DecimalFigure => (value === null ? null : abs(value));

function quotient(target: Ref, top: Ref, bottom: Ref, annualOnly = false): Rule {
  return {
    target,
    operands: [top, bottom],
    text: `= ${nameOf(top)} ({0}) / ${nameOf(bottom)} ({1})`,
    annualOnly,
    compute: ([t = null, b = null]) => ratio(t, b),
  };
}

function mirror(target: Ref, source: Ref, annualOnly: boolean): Rule {
  return {
    target,
    operands: [source],
    text: `= ${nameOf(source)} ({0})`,
    annualOnly,
    compute: ([value = null]) => value,
  };
}

function sum(target: Ref, operands: readonly Ref[], signs: readonly number[], text: string): Rule {
  const compute = (values: readonly DecimalFigure[]) =>
    values.reduce<DecimalFigure>(
      (total, value, i) =>
        total === null || value === null ? null : add(total, signed(value, signs[i] ?? 1)),
      ZERO,
    );
  return { target, operands, signs, text, annualOnly: false, compute };
}

function nameOf(ref: Ref): string {
  return ref.slice(ref.indexOf("|") + 1);
}

function metricRules(metrics: Metrics): Rule[] {
  const { ltm, total, net, cover } = metrics;
  return [
    quotient(total, DEBT, ltm),
    {
      target: net,
      operands: [NET_DEBT, DEBT, CASH, ltm],
      text: `= Net debt ({0}) / ${nameOf(ltm)} ({3})`,
      annualOnly: false,
      compute: ([written = null, debt = null, cash = null, ebitda = null]) =>
        ratio(written ?? (debt === null || cash === null ? null : sub(debt, cash)), ebitda),
    },
    {
      target: cover,
      operands: [ltm, INTEREST],
      text: `= ${nameOf(ltm)} ({0}) / |Cash interest| ({1})`,
      annualOnly: true,
      compute: ([ebitda = null, interest = null]) => ratio(ebitda, magnitude(interest)),
    },
  ];
}

const ltmMemo = (target: Ref, ebitda: Ref): Rule => ({
  ...quotient(target, DEBT, ebitda),
  ltmOnly: true,
});

// In dependency order: a rule reads only flows, or targets of rules above it.
const RULES: readonly Rule[] = [
  mirror(ADJ_CF, ADJ, false),
  mirror(ADJ_LTM, ADJ, true),
  mirror(STRUCT_LTM, STRUCT, true),
  quotient(ADJ_MARGIN, ADJ, REVENUE),
  sum(NET_DEBT, [DEBT, CASH], [1, -1], "= Total debt ({0}) − Cash ({1})"),
  sum(LIQUIDITY, [CASH, UNDRAWN], [1, 1], "= Cash ({0}) + Undrawn revolver ({1})"),
  quotient(SECURED_LEVERAGE, SECURED, ADJ_LTM),
  ...metricRules(ADJ_METRICS),
  ...metricRules(STRUCT_METRICS),
  ltmMemo(CM("Total-debt Multiple"), ADJ),
  ltmMemo(CM("Total-debt Structuring multiple"), STRUCT),
  quotient(FCF_TO_DEBT, FCF, DEBT, true),
  {
    target: CAPEX_TO_REVENUE,
    operands: [CAPEX, REVENUE],
    text: "= |Capex and intangibles| ({0}) / Revenue ({1})",
    annualOnly: true,
    compute: ([capex = null, revenue = null]) => ratio(magnitude(capex), revenue),
  },
];

// --- Working grid ----------------------------------------------------------------------------

export const cellKey = (rowId: string, periodId: string): string => `${rowId}:${periodId}`;

// Retain the legacy display limit for changed figures.
const LIMIT = parseBigDecimal(1e21);
const OUT_OF_RANGE = "The figure is out of range.";

const cleanZero = (value: number): number => (value === 0 ? 0 : value);

const inRange = (value: DecimalFigure): DecimalFigure =>
  value !== null && compare(abs(value), LIMIT) < 0 ? value : null;

export const parseFigure = (text: string | null | undefined): Figure => {
  if (text === null || text === undefined || text.trim() === "") return null;
  const value = Number(text);
  return Number.isFinite(value) ? cleanZero(value) : null;
};

// Baseline text is rounded to six places, so a smaller difference is no change.
const BASE_TOLERANCE = parseBigDecimal(5e-7);
const RELATIVE_TOLERANCE = parseBigDecimal(1e-12);
const differs = (a: DecimalFigure, b: DecimalFigure): boolean =>
  a === null || b === null
    ? a !== b
    : compare(abs(sub(a, b)), add(BASE_TOLERANCE, mul(RELATIVE_TOLERANCE, abs(b)))) > 0;

interface Working {
  row: ModelRow;
  source: ModelCell;
  base: DecimalFigure;
  value: DecimalFigure;
  overridden: boolean;
  scrubbed: boolean;
  // Rests on an analyst's own figure, so it may fill a cell the run left empty.
  analyst: boolean;
  reason: string | null;
}

function rowsByRef(model: Model): ReadonlyMap<Ref, ModelRow> {
  return new Map(
    model.sections.flatMap((section) =>
      section.rows.map((row) => [`${section.title}|${row.label}`, row] as const),
    ),
  );
}

class Grid {
  readonly rows: ReadonlyMap<Ref, ModelRow>;
  private readonly cells = new Map<string, Working>();

  constructor(private readonly model: Model) {
    this.rows = rowsByRef(model);
    for (const section of model.sections) {
      for (const row of section.rows) this.addRow(row);
    }
  }

  private addRow(row: ModelRow): void {
    for (const [periodId, source] of Object.entries(row.cells)) {
      const base = readFigure(source.value);
      this.cells.set(cellKey(row.id, periodId), {
        row,
        source,
        base,
        value: base,
        overridden: false,
        scrubbed: false,
        analyst: false,
        reason: source.reason,
      });
    }
  }

  get(ref: Ref, periodId: string): Working | undefined {
    const row = this.rows.get(ref);
    return row === undefined ? undefined : this.cells.get(cellKey(row.id, periodId));
  }

  value(ref: Ref, periodId: string): Figure {
    return asNumber(this.get(ref, periodId)?.value ?? null);
  }

  valueAt(key: string): DecimalFigure {
    return this.cells.get(key)?.value ?? null;
  }

  base(ref: Ref, periodId: string): DecimalFigure {
    return this.get(ref, periodId)?.base ?? null;
  }

  override(overrides: Readonly<Record<string, number>>): string[] {
    const applied: string[] = [];
    for (const [key, value] of Object.entries(overrides)) {
      if (!Number.isFinite(value)) throw new RangeError(`The figure for ${key} is not finite.`);
      const cell = this.cells.get(key);
      if (cell === undefined) continue;
      const figure = inRange(parseBigDecimal(value));
      const reason = figure === null ? OUT_OF_RANGE : null;
      Object.assign(cell, { value: figure, overridden: true, analyst: true, reason });
      applied.push(key);
    }
    return applied;
  }

  // The analyst's figure for the first of `refs` that carries one in this column.
  entered(refs: readonly Ref[], periodId: string): BigDecimal | undefined {
    for (const ref of refs) {
      const cell = this.get(ref, periodId);
      if (cell?.overridden === true && cell.value !== null) return cell.value;
    }
    return undefined;
  }

  // Move a cell by `change` from its baseline; an absent figure stays absent.
  shift(ref: Ref, periodId: string, change: BigDecimal): void {
    const cell = this.get(ref, periodId);
    if (cell === undefined || cell.base === null || change.coef === 0n) return;
    this.put(cell, add(cell.base, change), OUT_OF_RANGE, true);
  }

  put(cell: Working, next: DecimalFigure, gapReason: string, hasExactDelta = false): void {
    if (cell.overridden) return;
    const value = inRange(next);
    cell.scrubbed = hasExactDelta || differs(value, cell.base);
    cell.value = cell.scrubbed ? value : cell.base;
    if (cell.scrubbed) cell.reason = value === null ? gapReason : null;
  }

  derive(rule: Rule, period: ModelPeriod): void {
    const cell = this.get(rule.target, period.id);
    if (cell === undefined || !appliesTo(rule, period)) return;
    const inputs = rule.operands.map((ref) => this.get(ref, period.id));
    if (!inputs.some(isChanged)) return;
    const analyst = inputs.some((input) => input?.analyst === true);
    if (cell.base === null && !analyst) return;
    cell.analyst = cell.analyst || analyst;
    this.put(cell, derivedValue(rule, cell.base, inputs), gapReason(rule));
  }

  evaluated(): Record<string, EvaluatedCell> {
    return Object.fromEntries(
      [...this.cells].map(([key, cell]) => [key, toEvaluated(cell)] as const),
    );
  }

  get periods(): readonly ModelPeriod[] {
    return this.model.periods;
  }
}

const isPartYear = (period: ModelPeriod): boolean =>
  period.group === "quarterly" || period.group === "ytd";

const appliesTo = (rule: Rule, period: ModelPeriod): boolean =>
  !(rule.annualOnly && isPartYear(period)) && !(rule.ltmOnly === true && period.group !== "ltm");

const isChanged = (cell: Working | undefined): boolean =>
  cell !== undefined && (cell.overridden || cell.scrubbed);

const gapReason = (rule: Rule): string =>
  rule.signs === undefined
    ? `${nameOf(rule.operands.at(-1) ?? "")} is zero or negative, or a figure is missing.`
    : "A figure is missing or out of range.";

function derivedValue(
  rule: Rule,
  base: DecimalFigure,
  inputs: readonly (Working | undefined)[],
): DecimalFigure {
  const values = inputs.map((input) => input?.value ?? null);
  if (rule.signs === undefined || base === null) return rule.compute(values);
  // An operand the run wrote and that is now a gap leaves no sum; one never written moves nothing.
  if (inputs.some((input) => input !== undefined && input.base !== null && input.value === null)) {
    return null;
  }
  return inputs.reduce((total, input, i) => {
    const from = input?.base ?? null;
    const to = input?.value ?? null;
    return from === null || to === null
      ? total
      : add(total, signed(sub(to, from), rule.signs?.[i] ?? 1));
  }, base);
}

// --- Formatting ------------------------------------------------------------------------------

function formatFigure(value: DecimalFigure, kind: ModelRow["formatKind"]): string {
  const scaled = value !== null && kind === "percent" ? mul(value, HUNDRED) : value;
  if (scaled === null || inRange(scaled) === null) return "–";
  const places = kind === "multiple" ? 2 : 1;
  const suffix = { money: "", percent: "%", multiple: "x" }[kind];
  const text = `${groupedHalfUp(scaled, places)}${suffix}`;
  return scaled.coef < 0n && /[1-9]/.test(text) ? `(${text})` : text;
}

function exact(value: DecimalFigure, overridden: boolean): string | null {
  if (value === null) return null;
  // Override text uses six places. Calculated figures keep every significant place.
  if (overridden || value.exp >= -6) return toExactString(quantizeHalfEven(value, 6));
  return toExactString(value).replace(/(\.\d{6}\d*?)0+$/, "$1");
}

function toEvaluated(cell: Working): EvaluatedCell {
  const { source, value, overridden, scrubbed, reason, row } = cell;
  const changed = overridden || scrubbed;
  return {
    value: asNumber(value),
    exactText: changed ? exact(value, overridden) : source.value,
    display: changed ? formatFigure(value, row.formatKind) : source.display,
    isOverridden: overridden,
    isScrubbed: scrubbed,
    traceId: source.traceId,
    reason,
  };
}

// --- Forecast cascade ------------------------------------------------------------------------

// The rows that repeat those figures, on the same basis only.
function ebitdaMirrors(refs: readonly Ref[], basis: Basis): Ref[] {
  if (basis === "structuring_ebitda") return [STRUCT_LTM];
  return refs.includes(ADJ) ? [ADJ_CF, ADJ_LTM] : [];
}

// What one forecast year hands to the next.
interface Carry {
  baseRevenue: DecimalFigure;
  revenue: DecimalFigure;
  baseDebt: DecimalFigure;
  debt: DecimalFigure;
  cash: DecimalFigure;
  debtChange: BigDecimal;
  cashChange: BigDecimal;
  undrawnChange: BigDecimal;
  revolverDrawn: BigDecimal;
}

interface Year {
  grid: Grid;
  spec: ForecastEngineSpec;
  baseline: ForecastYearBaseline;
  assumptions: CaseAssumptions;
  // All of the case's years: an outflow's sign is read from them.
  years: readonly ForecastYearBaseline[];
  index: number;
}

const delta = (year: Year, driver: DriverId): BigDecimal =>
  readFigure(year.assumptions.deltas[driver]?.[year.index] ?? 0);

const signOf = (spec: ForecastEngineSpec, account: string): number =>
  spec.outflow_signs[account] ?? 1;

// The sign the forecast itself writes interest or capex with. `outflow_signs` also reads the
// historical columns, so it serves only where no forecast year has a figure.
function amountSign(year: Year, account: "interest" | "capex"): number {
  for (const baseline of [year.baseline, ...year.years]) {
    const written = readFigure(baseline[account]);
    if (written !== null && written.coef !== 0n) return written.coef < 0n ? -1 : 1;
  }
  return signOf(year.spec, account);
}

// Cash taxes and working capital may be a net inflow, so its own sign says nothing: the one that
// closes CFO = EBITDA − |interest| − outflow is taken. The forward model writes outflows as
// positive on the combined row.
function taxSign({ grid, spec, years }: Year): number {
  let outflowPositive = ZERO;
  let outflowNegative = ZERO;
  for (const year of years) {
    const [ebitda, interest, tax, cfo] = [year.ebitda, year.interest, year.tax_wc, year.cfo].map(
      readFigure,
    );
    if (ebitda == null || interest == null || tax == null || tax.coef === 0n || cfo == null)
      continue;
    const beforeTax = sub(sub(ebitda, abs(interest)), cfo);
    outflowPositive = add(outflowPositive, abs(sub(beforeTax, tax)));
    outflowNegative = add(outflowNegative, abs(add(beforeTax, tax)));
  }
  const order = compare(outflowPositive, outflowNegative);
  if (order !== 0) return order < 0 ? 1 : -1;
  return grid.rows.has(TAX) ? 1 : signOf(spec, "tax_wc");
}

// The rows that hold the EBITDA the forecast names. On a reported basis the Adj. EBITDA row moves
// too only where it is the same figure (no add-backs, CS-R8 case 1).
function ebitdaRows(grid: Grid, basis: Basis, periodId: string): Ref[] {
  if (basis === "structuring_ebitda") return [STRUCT];
  if (basis === "adj_ebitda") return [ADJ];
  const adjusted = grid.base(ADJ, periodId);
  const reported = grid.base(REPORTED, periodId);
  return adjusted !== null && reported !== null && compare(adjusted, reported) === 0
    ? [REPORTED, ADJ]
    : [REPORTED];
}

type Revenue = { base: DecimalFigure; next: DecimalFigure };

const scaledChange = (amount: BigDecimal, from: BigDecimal, to: BigDecimal): BigDecimal =>
  div38HalfEven(mul(sub(to, from), amount), from);

function revenueStep(year: Year, carry: Carry): Revenue {
  const base = readFigure(year.baseline.revenue);
  const entered = year.grid.entered([REVENUE], year.baseline.period_id);
  const growth = div38HalfEven(delta(year, "revenueGrowthPp"), HUNDRED);
  if (entered !== undefined) return { base, next: entered };
  if (base === null) return { base, next: null };
  const { revenue: prior, baseRevenue } = carry;
  if (prior === null || baseRevenue === null || baseRevenue.coef <= 0n) {
    return { base, next: mul(base, add(ONE, growth)) };
  }
  return { base, next: add(add(base, scaledChange(base, baseRevenue, prior)), mul(prior, growth)) };
}

interface Earnings {
  // EBITDA's change, and whether the year has an EBITDA at all.
  change: BigDecimal;
  known: boolean;
}

function ebitdaStep(year: Year, revenue: Revenue): Earnings {
  const { grid, baseline, spec } = year;
  const refs = ebitdaRows(grid, spec.ebitda_basis, baseline.period_id);
  const mirrors = ebitdaMirrors(refs, spec.ebitda_basis);
  const base = readFigure(baseline.ebitda);
  const entered = grid.entered([...refs, ...mirrors], baseline.period_id);
  const margin = div38HalfEven(delta(year, "ebitdaMarginPp"), HUNDRED);
  let next = entered ?? base;
  if (entered === undefined && base !== null && revenue.base !== null && revenue.base.coef !== 0n) {
    const to = revenue.next ?? revenue.base;
    next = add(add(base, scaledChange(base, revenue.base, to)), mul(to, margin));
  }
  const change = next === null || base === null ? ZERO : sub(next, base);
  if (base !== null || entered !== undefined) {
    for (const ref of refs) grid.shift(ref, baseline.period_id, change);
  }
  return { change, known: base !== null || entered !== undefined };
}

function shareMove(
  base: BigDecimal,
  revenue: Revenue,
  points: BigDecimal,
  statedShare: DecimalFigure = null,
): { scale: BigDecimal; adjustment: BigDecimal } {
  const { base: from, next: to } = revenue;
  if (from === null || to === null || (from.coef === 0n && statedShare === null)) {
    return { scale: ZERO, adjustment: ZERO };
  }
  return {
    scale: statedShare === null ? scaledChange(base, from, to) : mul(sub(to, from), statedShare),
    adjustment: mul(to, div38HalfEven(points, HUNDRED)),
  };
}

function capexStep(year: Year, revenue: Revenue, earnings: Earnings): BigDecimal {
  const { grid, baseline, assumptions } = year;
  const written = readFigure(baseline.capex);
  if (written === null) return ZERO;
  const sign = amountSign(year, "capex");
  const base = signed(written, sign);
  const entered = grid.entered([CAPEX], baseline.period_id);
  if (entered !== undefined) return sub(signed(entered, sign), base);
  const absolute = assumptions.capexMode === "absolute";
  const share = shareMove(base, revenue, delta(year, "capexPctRevenuePp"));
  const scale = absolute ? ZERO : share.scale;
  // Scenario percentage-point shocks remain incremental over a fixed-dollar assumption.
  const adjustment = add(share.adjustment, absolute ? delta(year, "capexAmount") : ZERO);
  grid.shift(CAPEX, baseline.period_id, signed(add(scale, adjustment), sign));
  return add(earnings.known ? scale : ZERO, adjustment);
}

const TAX_COMPONENTS = {
  cashTaxPct: ["cash_tax", "cash_tax_pct_revenue", CASH_TAX],
  workingCapitalPct: ["working_capital", "working_capital_pct_revenue", WORKING_CAPITAL],
} as const;

type SplitTaxDriver = keyof typeof TAX_COMPONENTS;

export function splitTaxSupplied(baseline: ForecastYearBaseline, driver: SplitTaxDriver): boolean {
  return readFigure(baseline[TAX_COMPONENTS[driver][0]]) !== null;
}

function splitTaxMove(year: Year, revenue: Revenue, driver: SplitTaxDriver) {
  const { grid, baseline, spec } = year;
  const [field, shareKey, ref] = TAX_COMPONENTS[driver];
  const amount = readFigure(baseline[field]);
  if (amount === null) return null;
  // A nonzero forecast pair identifies the column convention even when history differs.
  let sign = signOf(spec, field);
  for (const row of [baseline, ...year.years]) {
    const written = grid.base(ref, row.period_id);
    const other = readFigure(row[field]);
    if (written !== null && written.coef !== 0n && other !== null && other.coef !== 0n) {
      sign = written.coef * other.coef < 0n ? -1 : 1;
      break;
    }
  }
  const entered = grid.entered([ref], baseline.period_id);
  if (entered !== undefined) {
    return { amount, scale: ZERO, adjustment: sub(signed(entered, sign), amount) };
  }
  const move = shareMove(
    amount,
    revenue,
    delta(year, driver),
    readFigure(baseline.drivers[shareKey]),
  );
  grid.shift(ref, baseline.period_id, signed(add(move.scale, move.adjustment), sign));
  return { amount, ...move };
}

function taxStep(year: Year, revenue: Revenue, earnings: Earnings): BigDecimal {
  const { grid, baseline } = year;
  const written = readFigure(baseline.tax_wc);
  const sign = written === null ? 1 : taxSign(year);
  const base = written === null ? null : signed(written, sign);
  const entered = grid.entered([TAX], baseline.period_id);
  if (entered !== undefined) return base === null ? ZERO : sub(signed(entered, sign), base);
  const cashTax = splitTaxMove(year, revenue, "cashTaxPct");
  const workingCapital = splitTaxMove(year, revenue, "workingCapitalPct");
  const split = cashTax !== null || workingCapital !== null;
  // When only one component is available, scale the rest from the combined amount once.
  const residual =
    base === null || (cashTax !== null && workingCapital !== null)
      ? null
      : sub(sub(base, cashTax?.amount ?? ZERO), workingCapital?.amount ?? ZERO);
  const combined =
    residual === null ? null : shareMove(residual, revenue, split ? ZERO : delta(year, "taxWcPp"));
  const scale = add(
    add(cashTax?.scale ?? ZERO, workingCapital?.scale ?? ZERO),
    combined?.scale ?? ZERO,
  );
  const adjustment = split
    ? add(cashTax?.adjustment ?? ZERO, workingCapital?.adjustment ?? ZERO)
    : (combined?.adjustment ?? ZERO);
  if (base !== null) grid.shift(TAX, baseline.period_id, signed(add(scale, adjustment), sign));
  // Without an EBITDA, keep the cost-side revenue effect out of cash, as in the legacy model.
  return add(earnings.known ? scale : ZERO, adjustment);
}

function interestStep(year: Year, carry: Carry): BigDecimal {
  const { grid, baseline } = year;
  const sign = amountSign(year, "interest");
  const written = readFigure(baseline.interest);
  const base = written === null ? null : signed(written, sign);
  const entered = grid.entered([INTEREST], baseline.period_id);
  const points = div38HalfEven(delta(year, "interestRateBps"), BASIS_POINTS);
  if (entered !== undefined) return base === null ? ZERO : sub(signed(entered, sign), base);
  if (base === null || carry.debt === null) return ZERO;
  const { baseDebt, debt } = carry;
  const onDebt =
    baseDebt === null || baseDebt.coef <= 0n ? ZERO : scaledChange(base, baseDebt, debt);
  const change = add(onDebt, mul(debt, points));
  grid.shift(INTEREST, baseline.period_id, signed(change, sign));
  return change;
}

// CFO or FCF: the computed change, unless the analyst entered the figure itself.
function totalStep(year: Year, row: Ref, written: string | null, computed: BigDecimal): BigDecimal {
  const base = readFigure(written);
  const entered = year.grid.entered([row], year.baseline.period_id);
  if (entered !== undefined && base !== null) return sub(entered, base);
  if (base !== null) year.grid.shift(row, year.baseline.period_id, computed);
  return computed;
}

function operatingStep(
  year: Year,
  carry: Carry,
): { fcfChange: BigDecimal; revenue: DecimalFigure } {
  const { grid, baseline } = year;
  const revenue = revenueStep(year, carry);
  if (revenue.base !== null && revenue.next !== null) {
    grid.shift(REVENUE, baseline.period_id, sub(revenue.next, revenue.base));
  }
  const earnings = ebitdaStep(year, revenue);
  const interest = interestStep(year, carry);
  const tax = taxStep(year, revenue, earnings);
  const cfo = totalStep(year, CFO, baseline.cfo, sub(sub(earnings.change, interest), tax));
  const capex = capexStep(year, revenue, earnings);
  const fcfChange = totalStep(year, FCF, baseline.fcf, sub(cfo, capex));
  return { fcfChange, revenue: revenue.next };
}

// Dividends or acquisitions: the change in cash paid out. A row the run lacks stays empty, but
// the analyst's assumption still leaves the bank.
function payoutStep(year: Year, row: Ref, account: string, driver: DriverId): BigDecimal {
  const { grid, baseline, spec } = year;
  const sign = signOf(spec, account);
  const entered = grid.entered([row], baseline.period_id);
  const base = grid.base(row, baseline.period_id);
  const change =
    entered === undefined ? delta(year, driver) : signed(sub(entered, base ?? ZERO), sign);
  grid.shift(row, baseline.period_id, signed(change, sign));
  return change;
}

// The change in debt issued (negative is repaid); never more repaid than is owed.
function issuanceStep(year: Year, carry: Carry): BigDecimal {
  const { grid, baseline } = year;
  const entered = grid.entered([DEBT_ISSUED], baseline.period_id);
  const change =
    entered === undefined
      ? negate(delta(year, "debtRepayment"))
      : sub(entered, grid.base(DEBT_ISSUED, baseline.period_id) ?? ZERO);
  const debt = readFigure(baseline.closing_debt);
  // With nothing changed there is nothing to hold, whatever the baseline says.
  if (debt === null || (change.coef === 0n && carry.debtChange.coef >= 0n)) return change;
  return max(change, negate(add(debt, carry.debtChange)));
}

interface Balances {
  debt: BigDecimal;
  cash: BigDecimal;
  undrawn: BigDecimal;
  drawn: BigDecimal;
}

// Cash built up in the year repays debt (and restores any revolver draw); a shortfall below zero
// draws the revolver as far as it goes. The arguments are changes from the baseline.
function sweep(year: Year, opening: DecimalFigure, changes: Balances): Balances {
  const debt = readFigure(year.baseline.closing_debt);
  const cash = readFigure(year.baseline.closing_cash);
  const facility = readFigure(year.baseline.undrawn);
  if (debt === null || cash === null || opening === null) return changes;
  const next = { ...changes };
  // Only cash above zero is surplus: a shortfall carried in is recovered, never swept back to.
  const built = sub(add(cash, next.cash), max(ZERO, opening));
  const paid = max(ZERO, min(built, add(debt, next.debt)));
  // Never restored above the year's own facility.
  const restored =
    facility === null ? ZERO : min(min(paid, next.drawn), max(ZERO, negate(next.undrawn)));
  next.debt = sub(next.debt, paid);
  next.cash = sub(next.cash, paid);
  next.drawn = sub(next.drawn, restored);
  next.undrawn = add(next.undrawn, restored);
  if (facility === null) return next;
  const available = max(ZERO, add(facility, next.undrawn));
  const closing = { cash: add(cash, next.cash), drawn: ZERO };
  const { drawn } = runwayPeriod(closing, { available, minimumCash: ZERO });
  const draw = min(drawn, available);
  next.debt = add(next.debt, draw);
  next.cash = add(next.cash, draw);
  next.drawn = add(next.drawn, draw);
  next.undrawn = sub(next.undrawn, draw);
  return next;
}

const BALANCE_ROWS = [
  { row: DEBT, field: "closing_debt", key: "debt" },
  { row: CASH, field: "closing_cash", key: "cash" },
  { row: UNDRAWN, field: "undrawn", key: "undrawn" },
] as const;

// The closing balances, with any the analyst entered taking the place of the worked one.
function closeBalances(year: Year, worked: Balances): Balances {
  const next = { ...worked };
  const { grid, baseline } = year;
  for (const { row, field, key } of BALANCE_ROWS) {
    const base = readFigure(baseline[field]);
    const entered = grid.entered([row], baseline.period_id);
    if (entered !== undefined && base !== null) next[key] = sub(entered, base);
    else if (base !== null) grid.shift(row, baseline.period_id, next[key]);
    // An entered revolver balance bounds what is still to be restored.
    if (row === UNDRAWN && entered !== undefined) {
      next.drawn = min(next.drawn, max(ZERO, negate(next.undrawn)));
    }
  }
  return next;
}

function hasLevelEntry(year: Year): boolean {
  const levels = [DEBT, CASH, DEBT_ISSUED, UNDRAWN];
  return year.grid.entered(levels, year.baseline.period_id) !== undefined;
}

function financingStep(year: Year, carry: Carry, fcfChange: BigDecimal): Balances {
  const dividends = payoutStep(year, DIVIDENDS, "dividends", "distributions");
  const acquisitions = payoutStep(year, ACQUISITIONS, "acquisitions", "acquisitions");
  const issued = issuanceStep(year, carry);
  const scheduled: Balances = {
    debt: add(carry.debtChange, issued),
    cash: add(sub(sub(add(carry.cashChange, fcfChange), dividends), acquisitions), issued),
    undrawn: max(carry.undrawnChange, min(ZERO, negate(readFigure(year.baseline.undrawn) ?? ZERO))),
    drawn: carry.revolverDrawn,
  };
  const swept =
    year.assumptions.cashSweep && !hasLevelEntry(year)
      ? sweep(year, carry.cash, scheduled)
      : scheduled;
  const { grid, baseline } = year;
  grid.shift(DEBT_ISSUED, baseline.period_id, sub(swept.debt, carry.debtChange));
  grid.shift(NET_CASH, baseline.period_id, sub(swept.cash, carry.cashChange));
  return closeBalances(year, swept);
}

const moved = (base: DecimalFigure, change: BigDecimal): DecimalFigure =>
  base === null ? null : add(base, change);

function forecastYear(year: Year, carry: Carry): Carry {
  const { fcfChange, revenue } = operatingStep(year, carry);
  const balances = financingStep(year, carry, fcfChange);
  const baseDebt = readFigure(year.baseline.closing_debt);
  return {
    baseRevenue: readFigure(year.baseline.revenue),
    revenue,
    baseDebt,
    debt: moved(baseDebt, balances.debt),
    cash: moved(readFigure(year.baseline.closing_cash), balances.cash),
    debtChange: balances.debt,
    cashChange: balances.cash,
    undrawnChange: balances.undrawn,
    revolverDrawn: balances.drawn,
  };
}

// A caller may name a driver with no list, which the declared type does not show.
const deltaLists = ({ deltas }: CaseAssumptions): [string, readonly number[] | undefined][] =>
  Object.entries(deltas);

const ANCHOR_REFS = [REVENUE, DEBT, CASH] as const;

function findAnchorPeriodId(grid: Grid, spec: ForecastEngineSpec): string | null {
  if (spec.anchor_period_id !== null) return spec.anchor_period_id;
  const anchors = [
    [REVENUE, readFigure(spec.anchor_revenue)],
    [DEBT, readFigure(spec.anchor_closing_debt)],
    [CASH, readFigure(spec.anchor_closing_cash)],
  ] as const;
  const candidates = [...grid.periods]
    .filter((p) => p.group === "historic" || p.group === "ltm" || p.group === "pf")
    .reverse();
  const findMatch = (strict: boolean) =>
    candidates.find((period) => {
      let seen = false;
      for (const [ref, target] of anchors) {
        if (target === null) continue;
        const base = grid.base(ref, period.id);
        if (base === null ? strict : differs(base, target)) return false;
        if (base !== null) seen = true;
      }
      return seen;
    });
  return (findMatch(true) ?? findMatch(false))?.id ?? null;
}

function isActive(
  grid: Grid,
  anchorId: string | null,
  assumptions: CaseAssumptions,
  years: readonly ForecastYearBaseline[],
  overridden: readonly string[],
): boolean {
  const scrubbed = deltaLists(assumptions).some(
    ([, list]) => list?.some((value) => cleanNumericDelta(value) !== 0) ?? false,
  );
  const entered = years.some((year) =>
    overridden.some((key) => key.endsWith(`:${year.period_id}`)),
  );
  const anchorEntered =
    anchorId !== null && ANCHOR_REFS.some((ref) => grid.get(ref, anchorId)?.overridden === true);
  return scrubbed || assumptions.cashSweep || entered || anchorEntered;
}

function forecastCase(
  grid: Grid,
  spec: ForecastEngineSpec,
  caseId: CaseId,
  assumptions: CaseAssumptions,
  overridden: readonly string[],
  anchorId: string | null,
): void {
  const years = caseId === "base" ? spec.base_years : spec.downside_years;
  if (!isActive(grid, anchorId, assumptions, years, overridden)) return;
  const baseRevenue = readFigure(spec.anchor_revenue);
  const baseDebt = readFigure(spec.anchor_closing_debt);
  const baseCash = readFigure(spec.anchor_closing_cash);
  const revenue =
    (anchorId === null ? undefined : grid.entered([REVENUE], anchorId)) ?? baseRevenue;
  const debt = (anchorId === null ? undefined : grid.entered([DEBT], anchorId)) ?? baseDebt;
  const cash = (anchorId === null ? undefined : grid.entered([CASH], anchorId)) ?? baseCash;
  let carry: Carry = {
    baseRevenue,
    revenue,
    baseDebt,
    debt,
    cash,
    debtChange: debt !== null && baseDebt !== null ? sub(debt, baseDebt) : ZERO,
    cashChange: cash !== null && baseCash !== null ? sub(cash, baseCash) : ZERO,
    undrawnChange: ZERO,
    revolverDrawn: ZERO,
  };
  years.forEach((baseline, index) => {
    carry = forecastYear({ grid, spec, baseline, assumptions, years, index }, carry);
  });
}

// The year-earlier figure: the one implied by the run's own growth, moved by the change in the
// prior column; a prior column the run left empty counts only as the analyst entered it.
function priorFigure(
  base: DecimalFigure,
  growth: BigDecimal,
  prior: Working | undefined,
): DecimalFigure {
  const factor = add(ONE, growth);
  const implied = base === null || factor.coef === 0n ? null : div38HalfEven(base, factor);
  // Growth of -100% implies no prior figure, so the prior column's own is the only one.
  const known = prior?.value ?? null;
  if (known !== null && factor.coef === 0n) return known;
  if (prior === undefined || !isChanged(prior)) return implied;
  if (prior.value === null || prior.base === null) return prior.value;
  return implied === null ? null : add(implied, sub(prior.value, prior.base));
}

// Growth on the prior column moves by the change in both figures, keeping the run's own base.
function deriveGrowth(
  grid: Grid,
  target: Ref,
  source: Ref,
  ids: readonly string[],
  anchorId: string | null,
): void {
  ids.forEach((periodId, index) => {
    const cell = grid.get(target, periodId);
    const now = grid.get(source, periodId);
    const priorId = index === 0 ? anchorId : (ids[index - 1] ?? null);
    const prior = priorId === null ? undefined : grid.get(source, priorId);
    if (cell === undefined || cell.base === null || now === undefined) return;
    if (!isChanged(now) && !isChanged(prior)) return;
    const growth = ratio(now.value, priorFigure(now.base, cell.base, prior));
    grid.put(
      cell,
      growth === null ? null : sub(growth, ONE),
      "The prior-year figure is not positive.",
    );
  });
}

function derive(grid: Grid, spec: ForecastEngineSpec, anchorId: string | null): void {
  for (const rule of RULES) {
    for (const period of grid.periods) grid.derive(rule, period);
  }
  for (const years of [spec.base_years, spec.downside_years]) {
    const ids = years.map((year) => year.period_id);
    deriveGrowth(grid, REVENUE_YOY, REVENUE, ids, anchorId);
    deriveGrowth(grid, ADJ_YOY, ADJ, ids, anchorId);
  }
}

// --- KPIs and the chart series ---------------------------------------------------------------

// The tile's new figure inside its published decoration (`$412m` keeps `$`, `m` and no places).
function tileDisplay(
  published: string,
  value: DecimalFigure,
  kind: KpiModelRef["formatKind"],
): string {
  const parts = /^\(?-?([^\d(–-]*)\(?-?[\d,]*\d(\.\d+)?(.*?)\)?$/.exec(published);
  if (value === null || parts === null || kind === "percent") return formatFigure(value, kind);
  const [, prefix = "", fraction = "", suffix = ""] = parts;
  const figure = groupedHalfUp(value, Math.max(0, fraction.length - 1));
  const text = `${prefix}${figure}${suffix}`;
  return value.coef < 0n && /[1-9]/.test(figure) ? `(${text})` : text;
}

function liveCard(
  card: Kpis["liquidity"],
  cells: Readonly<Record<string, EvaluatedCell>>,
  grid: Grid,
): { card: Kpis["liquidity"]; modified: boolean } {
  const link = card.modelRef;
  if (link === null) return { card, modified: false };
  const at = (periodId: string) => cells[cellKey(link.rowId, periodId)];
  const linked = [link.primaryPeriodId, ...link.comparePeriodIds].map(at);
  const primary = linked[0];
  if (primary === undefined || !linked.some((c) => c?.isScrubbed || c?.isOverridden)) {
    return { card, modified: false };
  }
  // The published subline quotes the old figures, so it gives way to the Model's compare columns.
  const subline = link.comparePeriodIds.map((id) => {
    const label = grid.periods.find((period) => period.id === id)?.compactLabel ?? id;
    return `${label} ${at(id)?.display ?? "–"}`;
  });
  const primaryValue = grid.valueAt(cellKey(link.rowId, link.primaryPeriodId));
  return {
    card: {
      ...card,
      value: primary.exactText,
      display: tileDisplay(card.display, primaryValue, link.formatKind),
      subline,
    },
    modified: true,
  };
}

const KPI_KEYS = [
  "creditScore",
  "valuation",
  "ltmAdjEbitda",
  "ltmNetLeverage",
  "ltmInterestCover",
  "liquidity",
] as const satisfies readonly (keyof Kpis)[];

function liveKpis(
  kpis: Kpis,
  cells: Readonly<Record<string, EvaluatedCell>>,
  grid: Grid,
): { liveKpis: Kpis; modifiedKpis: ReadonlySet<keyof Kpis> } {
  const next = { ...kpis };
  const modified = new Set<keyof Kpis>();
  for (const key of KPI_KEYS) {
    const result = liveCard(kpis[key], cells, grid);
    next[key] = result.card;
    if (result.modified) modified.add(key);
  }
  return { liveKpis: next, modifiedKpis: modified };
}

const CASE_PREFIX = /^(Base|Downside)\s+/;
export const plainLabel = (label: string): string => label.replace(CASE_PREFIX, "");

function periodMatchKey(period: ModelPeriod, index: number, indexedFallback: boolean): string {
  if (CASE_PREFIX.test(period.label)) return `label:${plainLabel(period.label)}`;
  if (period.endDate !== null) return `end:${period.endDate}`;
  if (period.yearIndex !== null) return `yr:${String(period.yearIndex)}`;
  return indexedFallback ? `idx:${String(index)}` : `label:${plainLabel(period.label)}`;
}

interface ChartColumn {
  period: ModelPeriod;
  baseId: string;
  downsideId: string;
}

// History is one line shared by both cases; each forecast year pairs Base with Downside.
export function chartColumns(model: Model): readonly ChartColumn[] {
  const history = (["historic", "ltm", "pf"] as const).flatMap((group) =>
    model.periods.filter((period) => period.group === group),
  );
  const byId = new Map(model.periods.map((period) => [period.id, period]));
  const { base_years: base, downside_years: downside } = model.forecastEngine;
  const pickPeriods = (years: readonly ForecastYearBaseline[], group: "base" | "downside") =>
    years.length > 0
      ? years.flatMap((year) => {
          const period = byId.get(year.period_id);
          return period === undefined ? [] : [period];
        })
      : model.periods.filter((period) => period.group === group);
  const basePeriods = pickPeriods(base, "base");
  const downsidePeriods = pickPeriods(downside, "downside");
  const hasPrefixed = [...basePeriods, ...downsidePeriods].some((p) => CASE_PREFIX.test(p.label));
  const downsideByKey = new Map<string, ModelPeriod>();
  downsidePeriods.forEach((period, index) => {
    const matchKey = periodMatchKey(period, index, !hasPrefixed);
    if (!downsideByKey.has(matchKey)) downsideByKey.set(matchKey, period);
  });
  const matchedDownside = new Set<string>();
  const forecast: ChartColumn[] = basePeriods.map((period, index) => {
    const partner = downsideByKey.get(periodMatchKey(period, index, !hasPrefixed));
    if (partner !== undefined) matchedDownside.add(partner.id);
    return { period, baseId: period.id, downsideId: partner?.id ?? "" };
  });
  for (const period of downsidePeriods) {
    if (!matchedDownside.has(period.id)) {
      forecast.push({ period, baseId: "", downsideId: period.id });
    }
  }
  return [
    ...history.map((period) => ({ period, baseId: period.id, downsideId: period.id })),
    ...forecast,
  ];
}

function series(grid: Grid, model: Model): LeverageChartPoint[] {
  const basis = model.forecastEngine.ebitda_basis;
  const { net, cover } = metricsFor(basis);
  return chartColumns(model).map(({ period, baseId, downsideId }) => ({
    periodId: period.id,
    label: plainLabel(period.label),
    compactLabel: plainLabel(period.compactLabel),
    group: period.group,
    baseNetLeverage: grid.value(net, baseId),
    downsideNetLeverage: grid.value(net, downsideId),
    baseInterestCover: grid.value(cover, baseId),
    downsideInterestCover: grid.value(cover, downsideId),
    baseFcf: grid.value(FCF, baseId),
    downsideFcf: grid.value(FCF, downsideId),
    ebitdaBasis: basis,
  }));
}

function requireFinite(assumptions: CaseAssumptions): void {
  for (const [driver, list] of deltaLists(assumptions)) {
    if (list?.some((value) => !Number.isFinite(value)) === true) {
      throw new RangeError(`The ${driver} change is not finite.`);
    }
  }
}

export function evaluateModel(
  model: Model,
  kpis: Kpis,
  assumptions: ModelAssumptionsState,
  manualOverrides: Readonly<Record<string, number>>,
): EvaluatedModel {
  for (const side of [assumptions.base, assumptions.downside]) requireFinite(side);
  const spec = model.forecastEngine;
  const grid = new Grid(model);
  const overridden = grid.override(manualOverrides);
  const anchorId = findAnchorPeriodId(grid, spec);
  forecastCase(grid, spec, "base", assumptions.base, overridden, anchorId);
  forecastCase(grid, spec, "downside", assumptions.downside, overridden, anchorId);
  derive(grid, spec, anchorId);
  const cells = grid.evaluated();
  const kpiState = liveKpis(kpis, cells, grid);
  return {
    cells,
    ebitdaBasis: spec.ebitda_basis,
    hasAnyChanges: Object.values(cells).some((cell) => cell.isScrubbed || cell.isOverridden),
    overrideCount: overridden.length,
    liveKpis: kpiState.liveKpis,
    modifiedKpis: kpiState.modifiedKpis,
    leverageSeries: series(grid, model),
  };
}

// --- Formula Bar -----------------------------------------------------------------------------

export function columnLetter(colIndex: number): string {
  if (colIndex < 0) return "";
  const letter = String.fromCharCode(65 + (colIndex % 26));
  return colIndex < 26 ? letter : `${columnLetter(Math.floor(colIndex / 26) - 1)}${letter}`;
}

// The sheet's layout: period headings on row 1, labels in column A, and each section a title row
// followed by its rows.
function coordinate(model: Model, rowId: string, periodId: string): string {
  const periodIndex = model.periods.findIndex((period) => period.id === periodId);
  if (periodIndex < 0) return "";
  const column = columnLetter(periodIndex + 1);
  let line = 1;
  for (const section of model.sections) {
    line += 1;
    for (const row of section.rows) {
      line += 1;
      if (row.id === rowId) return `${column}${String(line)}`;
    }
  }
  return column;
}

// How the forecast cascade works a row, in words; `{n}` is the coordinate of operand n.
const FLOW_TEXT: Readonly<Record<Ref, readonly [string, readonly Ref[]]>> = {
  [REVENUE]: ["= Prior-year revenue × (1 + growth)", []],
  [REPORTED]: ["= Revenue ({0}) × EBITDA margin", [REVENUE]],
  [ADJ]: ["= Revenue ({0}) × EBITDA margin", [REVENUE]],
  [STRUCT]: ["= Revenue ({0}) × EBITDA margin", [REVENUE]],
  [INTEREST]: ["= Opening debt × interest rate", []],
  [TAX]: ["= Revenue ({0}) × cash tax and working capital share", [REVENUE]],
  [CASH_TAX]: ["= Revenue ({0}) × cash tax share", [REVENUE]],
  [WORKING_CAPITAL]: ["= Revenue ({0}) × working capital share", [REVENUE]],
  [CFO]: ["= Baseline CFO + change in EBITDA − change in interest, tax and working capital", []],
  [CAPEX]: ["= Baseline capex, scaled with revenue in % mode, + change from capex assumptions", []],
  [FCF]: ["= CFO ({0}) − |Capex and intangibles| ({1})", [CFO, CAPEX]],
  [DIVIDENDS]: ["= Baseline dividends + change in distributions", []],
  [ACQUISITIONS]: ["= Baseline acquisitions + change in acquisitions", []],
  [DEBT_ISSUED]: ["= Baseline debt issued − repayment − cash sweep + revolver draw", []],
  [NET_CASH]: ["= Change in cash ({0}) over the year", [CASH]],
  [CASH]: ["= Opening cash + FCF ({0}) − payouts + debt issued ({1})", [FCF, DEBT_ISSUED]],
  [DEBT]: ["= Opening debt + debt issued ({0})", [DEBT_ISSUED]],
  [UNDRAWN]: ["= Baseline undrawn revolver − net draw", []],
  [REVENUE_YOY]: ["= Revenue ({0}) / prior-year revenue − 1", [REVENUE]],
  [ADJ_YOY]: ["= Adj. EBITDA ({0}) / prior-year Adj. EBITDA − 1", [ADJ]],
};

function expressionFor(
  model: Model,
  evaluated: EvaluatedModel,
  row: Ref,
  periodId: string,
): string {
  const rows = rowsByRef(model);
  const at = (operand: Ref) => rows.get(operand)?.id;
  const forecast = FLOW_TEXT[row];
  const rule = RULES.find((r) => r.target === row);
  // Net debt and liquidity are rules; every other flow is worded above.
  const [text, operands] = forecast ?? [rule?.text ?? "= Recalculated", rule?.operands ?? []];
  const netDebt = at(NET_DEBT);
  const unwritten =
    operands[0] === NET_DEBT &&
    (netDebt === undefined || evaluated.cells[cellKey(netDebt, periodId)]?.value == null);
  const template = unwritten
    ? text.replace("Net debt ({0})", "(Total debt ({1}) − Cash ({2}))")
    : text;
  return template.replace(/\{(\d)\}/g, (_match, index: string) => {
    const id = at(operands[Number(index)] ?? "");
    return id === undefined ? "–" : coordinate(model, id, periodId);
  });
}

export function getCellFormula(
  model: Model,
  evaluated: EvaluatedModel,
  rowId: string,
  periodId: string,
): {
  ref: string;
  expression: string;
  kind: "formula" | "override" | "baseline" | "gap";
  isManualOverride: boolean;
  traceId: string | null;
} {
  const cell = evaluated.cells[cellKey(rowId, periodId)];
  const found = [...rowsByRef(model)].find(([, row]) => row.id === rowId);
  const answer = {
    ref: coordinate(model, rowId, periodId),
    isManualOverride: cell?.isOverridden ?? false,
    traceId: cell?.traceId ?? null,
  };
  if (cell?.isOverridden) return { ...answer, kind: "override", expression: "Manual override" };
  if (cell === undefined || found === undefined || cell.value === null) {
    return { ...answer, kind: "gap", expression: cell?.reason ?? "Not supplied in this run" };
  }
  if (!cell.isScrubbed) return { ...answer, kind: "baseline", expression: "Baseline run figure" };
  return {
    ...answer,
    kind: "formula",
    expression: expressionFor(model, evaluated, found[0], periodId),
  };
}

// --- Scrubber highlighting -------------------------------------------------------------------

const CASH_ROWS = [NET_CASH, CASH, NET_DEBT, LIQUIDITY];

// Every row a driver can move, given the rows that hold EBITDA and the metrics on that basis.
function affectedRows(
  driver: DriverId,
  ebitda: readonly Ref[],
  basis: Basis,
  laterYear: boolean,
): Ref[] {
  const { total, net, cover } = metricsFor(basis);
  const mirrors = ebitdaMirrors(ebitda, basis);
  const adjusted = ebitda.includes(ADJ) ? [ADJ_MARGIN, ADJ_YOY, SECURED_LEVERAGE] : [];
  // A reported basis without Adj. EBITDA moves no ratio built on an EBITDA.
  const ratios = mirrors.length > 0 ? [total, cover] : [];
  const onEarnings = [...ebitda, ...mirrors, ...adjusted, ...ratios];
  const onCash = [...CASH_ROWS, net];
  const operating = [FCF, FCF_TO_DEBT, ...onCash];
  // Less debt is less interest only from the year after the repayment.
  const onInterest = laterYear ? [INTEREST, CFO, FCF, cover] : [];
  const rows: Record<DriverId, Ref[]> = {
    revenueGrowthPp: [
      REVENUE,
      REVENUE_YOY,
      TAX,
      CASH_TAX,
      WORKING_CAPITAL,
      CAPEX,
      CFO,
      ...onEarnings,
      ...operating,
    ],
    ebitdaMarginPp: [CFO, ...onEarnings, ...operating],
    capexPctRevenuePp: [CAPEX, CAPEX_TO_REVENUE, ...operating],
    capexAmount: [CAPEX, CAPEX_TO_REVENUE, ...operating],
    taxWcPp: [TAX, CFO, ...operating],
    cashTaxPct: [CASH_TAX, TAX, CFO, ...operating],
    workingCapitalPct: [WORKING_CAPITAL, TAX, CFO, ...operating],
    interestRateBps: [INTEREST, CFO, cover, ...operating],
    distributions: [DIVIDENDS, ...onCash],
    acquisitions: [ACQUISITIONS, ...onCash],
    debtRepayment: [DEBT_ISSUED, DEBT, total, FCF_TO_DEBT, ...onCash, ...onInterest],
  };
  return rows[driver];
}

// `scope` is "all" or the forecast year's index, 0 for Y1; a change carries to the later years.
export function getAffectedCellKeys(
  model: Model,
  driverId: DriverId,
  caseId: CaseId,
  scope: "all" | number,
): ReadonlySet<string> {
  const spec = model.forecastEngine;
  const grid = new Grid(model);
  const years = caseId === "base" ? spec.base_years : spec.downside_years;
  const keys = new Set<string>();
  const first = scope === "all" ? 0 : scope;
  if (first < 0) return keys;
  for (const [offset, { period_id: periodId }] of years.slice(first).entries()) {
    const ebitda = ebitdaRows(grid, spec.ebitda_basis, periodId);
    for (const row of affectedRows(driverId, ebitda, spec.ebitda_basis, offset > 0)) {
      const id = grid.rows.get(row)?.id;
      if (id !== undefined && grid.base(row, periodId) !== null) keys.add(cellKey(id, periodId));
    }
  }
  return keys;
}

// --- Paste -----------------------------------------------------------------------------------

const NUMBER = /^([+-])?([$£€])?([+-])?(\d{1,3}(?:,\d{3})+|\d*)(\.\d+)?([%x])?$/;

function parseToken(token: string): number | null {
  const trimmed = token.trim();
  const bracketed = trimmed.startsWith("(") && trimmed.endsWith(")");
  const parts = NUMBER.exec(bracketed ? trimmed.slice(1, -1).trim() : trimmed);
  if (parts === null) return null;
  const [, outer, currency, inner, whole = "", fraction = "", unit] = parts;
  // An amount of money is not also a percentage or a multiple.
  if (currency !== undefined && unit !== undefined) return null;
  const signs = [outer, inner, bracketed ? "-" : undefined].filter((sign) => sign !== undefined);
  if (signs.length > 1 || `${whole}${fraction}` === "") return null;
  const size = Number(`${whole.replaceAll(",", "")}${fraction}`) / (unit === "%" ? 100 : 1);
  if (!Number.isFinite(size)) return null;
  return cleanZero(signs[0] === "-" ? -size : size);
}

// Rows and columns as copied from a spreadsheet. A blank, a dash or anything unreadable is null.
export function parseTsvPaste(tsvText: string): (number | null)[][] {
  const lines = tsvText.split(/\r\n|\n|\r/);
  if (lines.at(-1) === "") lines.pop();
  return lines.map((line) => line.split("\t").map(parseToken));
}
