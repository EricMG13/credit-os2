// The analyst's Base and Downside what-if over the run's Model. Every change is applied as a
// difference on the baseline figure, so an untouched cell keeps its written text exactly. The year
// rule is the forward model's (owners/cp2g.py `_year`): revenue compounds, EBITDA, capex and cash
// taxes with working capital are shares of revenue, and interest is charged on opening debt.
// Outflows are worked as positive amounts and written back with the handoff's own sign (CS-R3).
// Ratios follow CS-R7 and never mix EBITDA bases (CS-R8). Floats are used: these are the analyst's
// what-if figures, not the run's.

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

type Model = SnapshotPayload["model"];
type Kpis = SnapshotPayload["kpis"];
type Basis = ForecastEngineSpec["ebitda_basis"];
type CaseId = "base" | "downside";
type Figure = number | null;

export const DRIVER_IDS: readonly DriverId[] = [
  "revenueGrowthPp",
  "ebitdaMarginPp",
  "capexPctRevenuePp",
  "taxWcPp",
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
    taxWcPp: { min: -20, max: 20, step: 0.5 },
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
        all[driver] = cleanZero(allVal);
      }
      const yrMap = side.yearOverrides?.[driver];
      if (yrMap !== undefined) {
        const kept: Record<number, number> = {};
        for (const [key, val] of Object.entries(yrMap)) {
          if (!/^(?:0|[1-9]\d{0,2})$/.test(key)) continue;
          const idx = Number(key);
          if (idx >= 0 && idx < yearCount && typeof val === "number" && Number.isFinite(val)) {
            kept[idx] = cleanZero(val);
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
      return typeof raw === "number" && Number.isFinite(raw) ? cleanZero(raw) : 0;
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
): CaseAssumptions {
  const cleanAll: Partial<Record<DriverId, number>> = {};
  const cleanYears: Partial<Record<DriverId, Record<number, number>>> = {};
  const deltas: Partial<Record<DriverId, number[]>> = {};

  for (const driver of DRIVER_IDS) {
    const rawBase = all[driver];
    const baseVal =
      typeof rawBase === "number" && Number.isFinite(rawBase) ? cleanZero(rawBase) : 0;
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
        const pinVal = cleanZero(val);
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
  return materializeCase(all, years, side.cashSweep, yearCount);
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
  return materializeCase(all, years, side.cashSweep, yearCount);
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
  return materializeCase(all, years, side.cashSweep, yearCount);
}

export function resetAllDriverDelta(
  side: CaseAssumptions,
  driver: DriverId,
  yearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(side, yearCount);
  all[driver] = 0;
  return materializeCase(all, years, side.cashSweep, yearCount);
}

export function copyBaseToDownside(
  base: CaseAssumptions,
  baseYearCount: number,
  downYearCount: number,
): CaseAssumptions {
  const { all, years } = readCaseMatrix(base, baseYearCount);
  return materializeCase(all, years, base.cashSweep, downYearCount);
}

export function countCaseChanges(side: CaseAssumptions, yearCount: number): number {
  const { all, years } = readCaseMatrix(side, yearCount);
  let count = side.cashSweep ? 1 : 0;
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
  compute: (values: readonly Figure[]) => Figure;
  // Amounts move by the change in their operands, keeping what the run wrote on top.
  signs?: readonly number[];
}

const ratio = (top: Figure, bottom: Figure): Figure =>
  top === null || bottom === null || bottom <= 0 ? null : top / bottom;

const magnitude = (value: Figure): Figure => (value === null ? null : Math.abs(value));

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
  const compute = (values: readonly Figure[]) =>
    values.reduce<Figure>(
      (total, value, i) =>
        total === null || value === null ? null : total + value * (signs[i] ?? 1),
      0,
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
        ratio(written ?? (debt === null || cash === null ? null : debt - cash), ebitda),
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

// From here `toFixed` writes scientific notation.
const LIMIT = 1e21;
const OUT_OF_RANGE = "The figure is out of range.";

const cleanZero = (value: number): number => (value === 0 ? 0 : value);

const inRange = (value: Figure): Figure =>
  value !== null && Math.abs(value) < LIMIT ? cleanZero(value) : null;

export const parseFigure = (text: string | null | undefined): Figure => {
  if (text === null || text === undefined || text.trim() === "") return null;
  const value = Number(text);
  return Number.isFinite(value) ? cleanZero(value) : null;
};

// Baseline text is rounded to six places, so a smaller difference is no change.
const differs = (a: Figure, b: Figure): boolean =>
  a === null || b === null ? a !== b : Math.abs(a - b) > 5e-7 + 1e-12 * Math.abs(b);

interface Working {
  row: ModelRow;
  source: ModelCell;
  base: Figure;
  value: Figure;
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
      const base = parseFigure(source.value);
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
    return this.get(ref, periodId)?.value ?? null;
  }

  base(ref: Ref, periodId: string): Figure {
    return this.get(ref, periodId)?.base ?? null;
  }

  override(overrides: Readonly<Record<string, number>>): string[] {
    const applied: string[] = [];
    for (const [key, value] of Object.entries(overrides)) {
      if (!Number.isFinite(value)) throw new RangeError(`The figure for ${key} is not finite.`);
      const cell = this.cells.get(key);
      if (cell === undefined) continue;
      const figure = inRange(value);
      const reason = figure === null ? OUT_OF_RANGE : null;
      Object.assign(cell, { value: figure, overridden: true, analyst: true, reason });
      applied.push(key);
    }
    return applied;
  }

  // The analyst's figure for the first of `refs` that carries one in this column.
  entered(refs: readonly Ref[], periodId: string): number | undefined {
    for (const ref of refs) {
      const cell = this.get(ref, periodId);
      if (cell?.overridden === true && cell.value !== null) return cell.value;
    }
    return undefined;
  }

  // Move a cell by `change` from its baseline; an absent figure stays absent.
  shift(ref: Ref, periodId: string, change: number): void {
    const cell = this.get(ref, periodId);
    if (cell === undefined || cell.base === null) return;
    this.put(cell, cell.base + change, OUT_OF_RANGE);
  }

  put(cell: Working, next: Figure, gapReason: string): void {
    if (cell.overridden) return;
    const value = inRange(next);
    cell.scrubbed = differs(value, cell.base);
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

function derivedValue(rule: Rule, base: Figure, inputs: readonly (Working | undefined)[]): Figure {
  const values = inputs.map((input) => input?.value ?? null);
  if (rule.signs === undefined || base === null) return rule.compute(values);
  // An operand the run wrote and that is now a gap leaves no sum; one never written moves nothing.
  if (inputs.some((input) => input !== undefined && input.base !== null && input.value === null)) {
    return null;
  }
  return inputs.reduce<number>((total, input, i) => {
    const from = input?.base ?? null;
    const to = input?.value ?? null;
    return from === null || to === null ? total : total + (to - from) * (rule.signs?.[i] ?? 1);
  }, base);
}

// --- Formatting ------------------------------------------------------------------------------

const grouped = (value: number, places: number): string => {
  const [whole = "", part] = Math.abs(value).toFixed(places).split(".");
  const spaced = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return part === undefined ? spaced : `${spaced}.${part}`;
};

function formatFigure(value: Figure, kind: ModelRow["formatKind"]): string {
  const scaled = value !== null && kind === "percent" ? value * 100 : value;
  if (scaled === null || inRange(scaled) === null) return "–";
  const places = kind === "multiple" ? 2 : 1;
  const suffix = { money: "", percent: "%", multiple: "x" }[kind];
  const text = `${grouped(scaled, places)}${suffix}`;
  return scaled < 0 && /[1-9]/.test(text) ? `(${text})` : text;
}

const exact = (value: Figure): string | null =>
  value === null ? null : (Math.abs(value) < 5e-7 ? 0 : value).toFixed(6);

function toEvaluated(cell: Working): EvaluatedCell {
  const { source, value, overridden, scrubbed, reason, row } = cell;
  const changed = overridden || scrubbed;
  return {
    value,
    exactText: changed ? exact(value) : source.value,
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
  baseRevenue: Figure;
  revenue: Figure;
  baseDebt: Figure;
  debt: Figure;
  cash: Figure;
  debtChange: number;
  cashChange: number;
  undrawnChange: number;
  revolverDrawn: number;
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

const delta = (year: Year, driver: DriverId): number =>
  year.assumptions.deltas[driver]?.[year.index] ?? 0;

const signOf = (spec: ForecastEngineSpec, account: string): number =>
  spec.outflow_signs[account] ?? 1;

// The sign the forecast itself writes interest or capex with. `outflow_signs` also reads the
// historical columns, so it serves only where no forecast year has a figure.
function amountSign(year: Year, account: "interest" | "capex"): number {
  for (const baseline of [year.baseline, ...year.years]) {
    const written = parseFigure(baseline[account]);
    if (written !== null && written !== 0) return Math.sign(written);
  }
  return signOf(year.spec, account);
}

// Cash taxes and working capital may be a net inflow, so its own sign says nothing: the one that
// closes CFO = EBITDA − |interest| − outflow is taken. The forward model writes outflows as
// positive on the combined row.
function taxSign({ grid, spec, years }: Year): number {
  let outflowPositive = 0;
  let outflowNegative = 0;
  for (const year of years) {
    const [ebitda, interest, tax, cfo] = [year.ebitda, year.interest, year.tax_wc, year.cfo].map(
      parseFigure,
    );
    if (ebitda == null || interest == null || tax == null || tax === 0 || cfo == null) continue;
    const beforeTax = ebitda - Math.abs(interest);
    outflowPositive += Math.abs(beforeTax - tax - cfo);
    outflowNegative += Math.abs(beforeTax + tax - cfo);
  }
  if (outflowPositive !== outflowNegative) return outflowPositive < outflowNegative ? 1 : -1;
  return grid.rows.has(TAX) ? 1 : signOf(spec, "tax_wc");
}

// The rows that hold the EBITDA the forecast names. On a reported basis the Adj. EBITDA row moves
// too only where it is the same figure (no add-backs, CS-R8 case 1).
function ebitdaRows(grid: Grid, basis: Basis, periodId: string): Ref[] {
  if (basis === "structuring_ebitda") return [STRUCT];
  if (basis === "adj_ebitda") return [ADJ];
  const adjusted = grid.base(ADJ, periodId);
  return adjusted !== null && adjusted === grid.base(REPORTED, periodId)
    ? [REPORTED, ADJ]
    : [REPORTED];
}

function revenueStep(year: Year, carry: Carry): { base: Figure; next: Figure } {
  const base = parseFigure(year.baseline.revenue);
  const entered = year.grid.entered([REVENUE], year.baseline.period_id);
  const growth = delta(year, "revenueGrowthPp") / 100;
  if (entered !== undefined) return { base, next: entered };
  if (base === null) return { base, next: null };
  const { revenue: prior, baseRevenue } = carry;
  if (prior === null || baseRevenue === null || baseRevenue <= 0) {
    return { base, next: base * (1 + growth) };
  }
  return { base, next: base + ((prior - baseRevenue) * base) / baseRevenue + prior * growth };
}

interface Earnings {
  // EBITDA's change, and whether the year has an EBITDA at all.
  change: number;
  known: boolean;
}

function ebitdaStep(year: Year, revenue: { base: Figure; next: Figure }): Earnings {
  const { grid, baseline, spec } = year;
  const refs = ebitdaRows(grid, spec.ebitda_basis, baseline.period_id);
  const mirrors = ebitdaMirrors(refs, spec.ebitda_basis);
  const base = parseFigure(baseline.ebitda);
  const entered = grid.entered([...refs, ...mirrors], baseline.period_id);
  const margin = delta(year, "ebitdaMarginPp") / 100;
  let next = entered ?? base;
  if (entered === undefined && base !== null && revenue.base !== null && revenue.base !== 0) {
    const to = revenue.next ?? revenue.base;
    next = base + ((to - revenue.base) * base) / revenue.base + to * margin;
  }
  const change = next === null || base === null ? 0 : next - base;
  if (base !== null || entered !== undefined) {
    for (const ref of refs) grid.shift(ref, baseline.period_id, change);
  }
  return { change, known: base !== null || entered !== undefined };
}

// Capex and cash taxes with working capital: shares of revenue. Returns the change in the cash
// paid. Without an EBITDA the revenue effect is shown on its row but not taken to cash, which
// would otherwise move on the cost side alone.
function shareStep(
  year: Year,
  account: "capex" | "tax_wc",
  ref: Ref,
  driver: DriverId,
  revenue: { base: Figure; next: Figure },
  earnings: Earnings,
): number {
  const { grid, baseline } = year;
  const sign = account === "tax_wc" ? taxSign(year) : amountSign(year, account);
  const written = parseFigure(baseline[account]);
  const base = written === null ? null : written * sign;
  const entered = grid.entered([ref], baseline.period_id);
  const points = delta(year, driver) / 100;
  if (entered !== undefined) return base === null ? 0 : entered * sign - base;
  if (base === null || revenue.base === null || revenue.base === 0 || revenue.next === null) {
    return 0;
  }
  const scale = ((revenue.next - revenue.base) * base) / revenue.base;
  const added = revenue.next * points;
  grid.shift(ref, baseline.period_id, (scale + added) * sign);
  return (earnings.known ? scale : 0) + added;
}

function interestStep(year: Year, carry: Carry): number {
  const { grid, baseline } = year;
  const sign = amountSign(year, "interest");
  const written = parseFigure(baseline.interest);
  const base = written === null ? null : written * sign;
  const entered = grid.entered([INTEREST], baseline.period_id);
  const points = delta(year, "interestRateBps") / 10_000;
  if (entered !== undefined) return base === null ? 0 : entered * sign - base;
  if (base === null || carry.debt === null) return 0;
  const { baseDebt, debt } = carry;
  const onDebt = baseDebt === null || baseDebt <= 0 ? 0 : ((debt - baseDebt) * base) / baseDebt;
  const change = onDebt + debt * points;
  grid.shift(INTEREST, baseline.period_id, change * sign);
  return change;
}

// CFO or FCF: the computed change, unless the analyst entered the figure itself.
function totalStep(year: Year, row: Ref, written: string | null, computed: number): number {
  const base = parseFigure(written);
  const entered = year.grid.entered([row], year.baseline.period_id);
  if (entered !== undefined && base !== null) return entered - base;
  if (base !== null) year.grid.shift(row, year.baseline.period_id, computed);
  return computed;
}

function operatingStep(year: Year, carry: Carry): { fcfChange: number; revenue: Figure } {
  const { grid, baseline } = year;
  const revenue = revenueStep(year, carry);
  if (revenue.base !== null && revenue.next !== null) {
    grid.shift(REVENUE, baseline.period_id, revenue.next - revenue.base);
  }
  const earnings = ebitdaStep(year, revenue);
  const interest = interestStep(year, carry);
  const tax = shareStep(year, "tax_wc", TAX, "taxWcPp", revenue, earnings);
  const cfo = totalStep(year, CFO, baseline.cfo, earnings.change - interest - tax);
  const capex = shareStep(year, "capex", CAPEX, "capexPctRevenuePp", revenue, earnings);
  const fcfChange = totalStep(year, FCF, baseline.fcf, cfo - capex);
  return { fcfChange, revenue: revenue.next };
}

// Dividends or acquisitions: the change in cash paid out. A row the run lacks stays empty, but
// the analyst's assumption still leaves the bank.
function payoutStep(year: Year, row: Ref, account: string, driver: DriverId): number {
  const { grid, baseline, spec } = year;
  const sign = signOf(spec, account);
  const entered = grid.entered([row], baseline.period_id);
  const base = grid.base(row, baseline.period_id);
  const change = entered === undefined ? delta(year, driver) : (entered - (base ?? 0)) * sign;
  grid.shift(row, baseline.period_id, change * sign);
  return change;
}

// The change in debt issued (negative is repaid); never more repaid than is owed.
function issuanceStep(year: Year, carry: Carry): number {
  const { grid, baseline } = year;
  const entered = grid.entered([DEBT_ISSUED], baseline.period_id);
  const change =
    entered === undefined
      ? -delta(year, "debtRepayment")
      : entered - (grid.base(DEBT_ISSUED, baseline.period_id) ?? 0);
  const debt = parseFigure(baseline.closing_debt);
  // With nothing changed there is nothing to hold, whatever the baseline says.
  if (debt === null || (change === 0 && carry.debtChange >= 0)) return change;
  return Math.max(change, -(debt + carry.debtChange));
}

interface Balances {
  debt: number;
  cash: number;
  undrawn: number;
  drawn: number;
}

// Cash built up in the year repays debt (and restores any revolver draw); a shortfall below zero
// draws the revolver as far as it goes. The arguments are changes from the baseline.
function sweep(year: Year, opening: Figure, changes: Balances): Balances {
  const debt = parseFigure(year.baseline.closing_debt);
  const cash = parseFigure(year.baseline.closing_cash);
  const facility = parseFigure(year.baseline.undrawn);
  if (debt === null || cash === null || opening === null) return changes;
  const next = { ...changes };
  // Only cash above zero is surplus: a shortfall carried in is recovered, never swept back to.
  const built = cash + next.cash - Math.max(0, opening);
  const paid = Math.max(0, Math.min(built, debt + next.debt));
  // Never restored above the year's own facility.
  const restored = facility === null ? 0 : Math.min(paid, next.drawn, Math.max(0, -next.undrawn));
  next.debt -= paid;
  next.cash -= paid;
  next.drawn -= restored;
  next.undrawn += restored;
  if (facility === null) return next;
  const draw = Math.max(0, Math.min(-(cash + next.cash), facility + next.undrawn));
  next.debt += draw;
  next.cash += draw;
  next.drawn += draw;
  next.undrawn -= draw;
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
    const base = parseFigure(baseline[field]);
    const entered = grid.entered([row], baseline.period_id);
    if (entered !== undefined && base !== null) next[key] = entered - base;
    else if (base !== null) grid.shift(row, baseline.period_id, next[key]);
    // An entered revolver balance bounds what is still to be restored.
    if (row === UNDRAWN && entered !== undefined) {
      next.drawn = Math.min(next.drawn, Math.max(0, -next.undrawn));
    }
  }
  return next;
}

function hasLevelEntry(year: Year): boolean {
  const levels = [DEBT, CASH, DEBT_ISSUED, UNDRAWN];
  return year.grid.entered(levels, year.baseline.period_id) !== undefined;
}

function financingStep(year: Year, carry: Carry, fcfChange: number): Balances {
  const dividends = payoutStep(year, DIVIDENDS, "dividends", "distributions");
  const acquisitions = payoutStep(year, ACQUISITIONS, "acquisitions", "acquisitions");
  const issued = issuanceStep(year, carry);
  const scheduled: Balances = {
    debt: carry.debtChange + issued,
    cash: carry.cashChange + fcfChange - dividends - acquisitions + issued,
    undrawn: Math.max(carry.undrawnChange, Math.min(0, -(parseFigure(year.baseline.undrawn) ?? 0))),
    drawn: carry.revolverDrawn,
  };
  const swept =
    year.assumptions.cashSweep && !hasLevelEntry(year)
      ? sweep(year, carry.cash, scheduled)
      : scheduled;
  const { grid, baseline } = year;
  grid.shift(DEBT_ISSUED, baseline.period_id, swept.debt - carry.debtChange);
  grid.shift(NET_CASH, baseline.period_id, swept.cash - carry.cashChange);
  return closeBalances(year, swept);
}

const moved = (base: Figure, change: number): Figure => (base === null ? null : base + change);

function forecastYear(year: Year, carry: Carry): Carry {
  const { fcfChange, revenue } = operatingStep(year, carry);
  const balances = financingStep(year, carry, fcfChange);
  const baseDebt = parseFigure(year.baseline.closing_debt);
  return {
    baseRevenue: parseFigure(year.baseline.revenue),
    revenue,
    baseDebt,
    debt: moved(baseDebt, balances.debt),
    cash: moved(parseFigure(year.baseline.closing_cash), balances.cash),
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
    [REVENUE, parseFigure(spec.anchor_revenue)],
    [DEBT, parseFigure(spec.anchor_closing_debt)],
    [CASH, parseFigure(spec.anchor_closing_cash)],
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
    ([, list]) => list?.some((value) => value !== 0) === true,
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
  const baseRevenue = parseFigure(spec.anchor_revenue);
  const baseDebt = parseFigure(spec.anchor_closing_debt);
  const baseCash = parseFigure(spec.anchor_closing_cash);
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
    debtChange: debt !== null && baseDebt !== null ? debt - baseDebt : 0,
    cashChange: cash !== null && baseCash !== null ? cash - baseCash : 0,
    undrawnChange: 0,
    revolverDrawn: 0,
  };
  years.forEach((baseline, index) => {
    carry = forecastYear({ grid, spec, baseline, assumptions, years, index }, carry);
  });
}

// The year-earlier figure: the one implied by the run's own growth, moved by the change in the
// prior column; a prior column the run left empty counts only as the analyst entered it.
function priorFigure(base: Figure, growth: number, prior: Working | undefined): Figure {
  const raw = base === null ? null : base / (1 + growth);
  const implied = raw !== null && Number.isFinite(raw) ? raw : null;
  // Growth of -100% implies no prior figure, so the prior column's own is the only one.
  const known = prior?.value ?? null;
  if (known !== null && (growth === -1 || (base !== null && implied === null))) return known;
  if (prior === undefined || !isChanged(prior)) return implied;
  if (prior.value === null || prior.base === null) return prior.value;
  return implied === null ? null : implied + prior.value - prior.base;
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
    grid.put(cell, growth === null ? null : growth - 1, "The prior-year figure is not positive.");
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
function tileDisplay(published: string, value: Figure, kind: KpiModelRef["formatKind"]): string {
  const parts = /^\(?-?([^\d(–-]*)\(?-?[\d,]*\d(\.\d+)?(.*?)\)?$/.exec(published);
  if (value === null || parts === null || kind === "percent") return formatFigure(value, kind);
  const [, prefix = "", fraction = "", suffix = ""] = parts;
  const figure = grouped(value, Math.max(0, fraction.length - 1));
  const text = `${prefix}${figure}${suffix}`;
  return value < 0 && /[1-9]/.test(figure) ? `(${text})` : text;
}

function liveCard(
  card: Kpis["liquidity"],
  cells: Readonly<Record<string, EvaluatedCell>>,
  periods: readonly ModelPeriod[],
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
    const label = periods.find((period) => period.id === id)?.compactLabel ?? id;
    return `${label} ${at(id)?.display ?? "–"}`;
  });
  return {
    card: {
      ...card,
      value: primary.exactText,
      display: tileDisplay(card.display, primary.value, link.formatKind),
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
  periods: readonly ModelPeriod[],
): { liveKpis: Kpis; modifiedKpis: ReadonlySet<keyof Kpis> } {
  const next = { ...kpis };
  const modified = new Set<keyof Kpis>();
  for (const key of KPI_KEYS) {
    const result = liveCard(kpis[key], cells, periods);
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
  const kpiState = liveKpis(kpis, cells, model.periods);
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
  [CFO]: ["= Baseline CFO + change in EBITDA − change in interest, tax and working capital", []],
  [CAPEX]: ["= Revenue ({0}) × capex share", [REVENUE]],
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
    revenueGrowthPp: [REVENUE, REVENUE_YOY, TAX, CAPEX, CFO, ...onEarnings, ...operating],
    ebitdaMarginPp: [CFO, ...onEarnings, ...operating],
    capexPctRevenuePp: [CAPEX, CAPEX_TO_REVENUE, ...operating],
    taxWcPp: [TAX, CFO, ...operating],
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
