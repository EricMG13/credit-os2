import { displayNumber } from "@/utils/displayNumber";
import { containsReference, readerText } from "../publishedReport";
import { readerReason } from "../report/overview/reason";
import { drawnReason } from "./drawnQualifications";
import {
  analyzeScenarioPeriods,
  isForecastPeriod,
  periodsInOrder,
  scenarioComparisonNotice,
  scenarioGroupLabels,
  type ScenarioPeriodObservation,
} from "./scenarioPeriods";
import { amount, items, record, stringsIn, word } from "./visualData";

interface GridColumn {
  caseKey?: string;
  writtenGroup?: string;
  label: string;
  group: string;
  start: string;
  end: string;
}

interface GridRow {
  id?: string;
  writtenUnit?: string;
  kind?: string;
  label: string;
  band: string;
  total: boolean;
  cells: Record<string, unknown>[];
}

export interface Grid {
  columns: GridColumn[];
  rows: GridRow[];
}

export function gridOf(raw: unknown): Grid | null {
  const data = record(raw);
  const columns = items(data.columns).map((rawColumn) => {
    const column = record(rawColumn);
    return {
      caseKey: word(column.case) || undefined,
      label: word(column.label),
      group: word(column.group),
      start: word(column.start),
      end: word(column.end),
    };
  });
  if (!columns.length || columns.some((column) => !column.label || !column.group)) return null;
  const rows = items(data.rows).map((rawRow) => {
    const row = record(rawRow);
    return {
      id: word(row.id) || undefined,
      label: word(row.label),
      band: word(row.band),
      kind: word(row.kind),
      total: row.total === true,
      cells: items(row.cells).map(record),
    };
  });
  if (
    !rows.length ||
    rows.some(
      (row) =>
        !row.label ||
        row.cells.length !== columns.length ||
        row.cells.some((cell) => !word(cell.display)),
    )
  )
    return null;
  return { columns, rows };
}

export const caseLabels: Record<string, string> = {
  "Base case": "Base case",
  "Downside case": "Downside case",
  Upside: "Upside case",
  "Downside (CP-2G drivers)": "Downside drivers",
};

export function forecastCaseLabel(group: string, downsideNote = "") {
  if (
    group === "Downside case" &&
    downsideNote.startsWith("Downside case is the stress case: a shock applied")
  )
    return "Downside shock";
  return Object.hasOwn(caseLabels, group) ? (caseLabels[group] ?? group) : group;
}

export const downsideNoteOf = (cashflow: Record<string, unknown>) =>
  stringsIn(cashflow.notes).find((note) => note.startsWith("Downside case is"));

/** A model's case names by raw group, from `forecastCaseNames`. */
export type CaseNames = ReadonlyMap<string, string>;

/** The one naming of a model's cases: a distinct reader name for every raw group in its cash flow
 * grid and its `other` grid. It is built from the model's whole cash flow record where the model
 * is known and passed down, so a raw group has one name wherever the page names it. A group whose
 * label is unique keeps that label; groups that share a label are told apart by their raw group
 * as reader text or a worded ordinal, never a module code (`scenarioGroupLabels`). */
export function forecastCaseNames(cashflow: unknown): CaseNames {
  const raw = record(cashflow);
  const downsideNote = downsideNoteOf(raw);
  const groups = [gridOf(raw), gridOf(raw.other)].flatMap(
    (grid) => grid?.columns.map(({ group }) => group) ?? [],
  );
  return scenarioGroupLabels(
    [...new Set(groups)],
    (group) => forecastCaseLabel(group, downsideNote),
    readerText,
  );
}

/** A comparison table's cell for a period the case has no column for; a figure the case
 * publishes as unavailable keeps its recorded reason or the table's own "n.a.". */
export const NOT_PUBLISHED = "Not published";

export const CASH_PROXY = "Cash proxy (not issuer free cash flow)";

interface CashProxyObservation extends ScenarioPeriodObservation {
  cell?: Record<string, unknown>;
  placeholder?: boolean;
}

function cashProxyObservations(grid: Grid, other: Grid | null) {
  const observations: CashProxyObservation[] = [];
  for (const source of [grid, other]) {
    if (!source) continue;
    const rows = source.rows.filter((row) => row.label === CASH_PROXY);
    const row = rows.length === 1 ? rows[0] : undefined;
    if (row)
      source.columns.forEach((column, index) => {
        const cell = row.cells[index];
        if (isForecastPeriod(column.label)) {
          observations.push({
            period: column.label,
            group: column.group,
            start: column.start,
            end: column.end,
            cell,
          });
          return;
        }
        if (
          column.group === "Downside case" &&
          column.label === "Downside" &&
          cell?.status !== "value"
        )
          observations.push({
            period: column.label,
            group: column.group,
            start: column.start,
            end: column.end,
            cell,
            placeholder: true,
          });
      });
  }
  return observations;
}

function cashProxyCaseRows(observations: CashProxyObservation[], names: CaseNames) {
  const cases = new Map<string, CashProxyObservation[]>();
  for (const observation of observations) {
    const group = cases.get(observation.group) ?? [];
    group.push(observation);
    cases.set(observation.group, group);
  }
  return [...cases]
    .sort(([a], [b]) => Object.keys(caseLabels).indexOf(a) - Object.keys(caseLabels).indexOf(b))
    .map(([group, entries]) => {
      const name = names.get(group) ?? group;
      const placeholder = entries.find(({ placeholder: isPlaceholder }) => isPlaceholder);
      const dated = entries.filter(({ placeholder: isPlaceholder }) => !isPlaceholder);
      const latestPeriod = periodsInOrder(dated.map(({ period }) => period)).at(-1);
      const latest = latestPeriod ? dated.filter(({ period }) => period === latestPeriod) : [];
      const duplicate = latest.length > 1;
      // A placeholder column is not a period: such a case records no period or dates.
      const placeholderOnly = placeholder !== undefined && dated.length === 0;
      const selected = placeholderOnly ? placeholder : latest[0];
      const undated = duplicate || placeholderOnly;
      return {
        group,
        name,
        period: placeholderOnly ? undefined : selected?.period,
        start: undated ? undefined : selected?.start,
        end: undated ? undefined : selected?.end,
        value:
          !duplicate && selected?.cell?.status === "value"
            ? amount(word(selected.cell.exact))
            : null,
        reason: duplicate
          ? `More than one published observation uses ${latestPeriod ?? "the same period"}; no single value is shown.`
          : drawnReason(word(selected?.cell?.reason)) || undefined,
        duplicate,
      };
    });
}

/** The chart draws at most this many cases against each other. */
const COMPARED_CASES = 6;

/** The cash proxy by case. `names` is the model's one case naming (`forecastCaseNames`). */
export function cashProxyCases(grid: Grid, other: Grid | null, names: CaseNames) {
  const observations = cashProxyObservations(grid, other);
  const actual = observations.filter(({ placeholder }) => !placeholder);
  const analysis = analyzeScenarioPeriods(actual);
  const groups = [...new Set(actual.map(({ group }) => group))].sort(
    (a, b) => Object.keys(caseLabels).indexOf(a) - Object.keys(caseLabels).indexOf(b),
  );
  const singleGroup = groups.length === 1 ? groups[0] : undefined;
  const periods = singleGroup
    ? periodsInOrder([
        ...new Set(
          analysis.uniqueObservations
            .filter(({ group }) => group === singleGroup)
            .map(({ period }) => period),
        ),
      ])
    : analysis.periods.map(({ period }) => period);
  const validGroups = groups.length <= COMPARED_CASES;
  const series = validGroups
    ? groups.map((group) => cashProxySeries(group, names.get(group) ?? group, periods, actual))
    : [];
  const scenarios = cashProxyCaseRows(observations, names);
  return {
    periods,
    series,
    rows: series.map(({ name, cells }) => ({ label: name, cells })),
    observations: analysis.uniqueObservations,
    scenarios,
    // What the reader is told about the comparison, each sentence from its own fact.
    notice: validGroups
      ? scenarioComparisonNotice(analysis)
      : "More than six cases are published, so the cash proxy comparison is not drawn.",
    // Whether the cases are drawn against each other: not when they share no period or are
    // more than the chart draws.
    compared: validGroups && !analysis.noSharedPeriod,
    comparison: !singleGroup,
  };
}

function cashProxySeries(
  group: string,
  name: string,
  periods: string[],
  observations: CashProxyObservation[],
) {
  const matching = periods.map((period) => {
    const cells = observations.filter((cell) => cell.group === group && cell.period === period);
    return cells.length === 1 ? cells[0]?.cell : undefined;
  });
  const values = matching.map((cell) =>
    cell?.status === "value" ? amount(word(cell.exact)) : null,
  );
  // The figure as the model wrote it, drawn through the one number notation.
  const drawn = (cell: Record<string, unknown> | undefined, context: "table" | "inline") =>
    displayNumber(word(cell?.exact), null, context);
  return {
    group,
    name,
    values,
    labels: values.map((value, index) =>
      index === values.length - 1 && value !== null ? drawn(matching[index], "inline") : null,
    ),
    cells: matching.map((cell, index) => {
      const value = values[index];
      if (!cell) return NOT_PUBLISHED;
      return typeof value === "number"
        ? drawn(cell, "table")
        : drawnReason(word(cell.reason)) || null;
    }),
    reasons: matching.map((cell) => drawnReason(word(cell?.reason))),
  };
}

export function forecastCaseOptions(model: unknown) {
  const cashflow = record(record(model).cashflow);
  const grid = gridOf(cashflow);
  if (!grid) return [];
  const { scenarios, notice } = cashProxyCases(
    grid,
    gridOf(cashflow.other),
    forecastCaseNames(cashflow),
  );
  return scenarios.map(({ group, name, period, start, end, value, reason }) => ({
    name,
    rawGroup: group,
    period,
    value,
    units: word(cashflow.units) || "Units not recorded",
    description: caseDescription(group, stringsIn(cashflow.notes)),
    ...(start && end ? { periodStart: start, periodEnd: end } : {}),
    ...(reason && value === null ? { reason } : {}),
    ...(notice ? { comparisonNotice: notice } : {}),
  }));
}

function caseDescription(name: string, notes: string[]) {
  const prefix = name === "Downside shock" ? "Downside case is" : `${name} is`;
  const found = notes.find((note) => note.startsWith(prefix) && !containsReference(note));
  return found && readerText(found);
}

export interface ScopePassage {
  text: string;
  recorded: string;
}

function scopePassages(passages: string[]): ScopePassage[] {
  return [...new Set(passages)].flatMap((recorded) =>
    [...new Set(recorded.split(/(?<=[.!?])\s+(?=[A-Z])/u))]
      .filter((sentence) => !containsReference(sentence) && !/\bCP-[A-Z0-9]+\b/u.test(sentence))
      .map((text) => ({ text, recorded })),
  );
}

export function basePassages(cashflow: Record<string, unknown>) {
  return scopePassages(stringsIn(cashflow.notes).filter((note) => note.startsWith("Base case is")));
}

export function limitPassages(cashflow: Record<string, unknown>) {
  return scopePassages(
    stringsIn(cashflow.limits).filter((limit) =>
      /unreviewed|not analytical review|base period|base interest|not comparable|not modelled|standalone|perimeter|machine input.*zero/i.test(
        limit,
      ),
    ),
  );
}

/**
 * The scope qualifications the Forecast page lists: the base case's own notes, then every limit the
 * model records, in its order, each with the recorded text its trace opens. A limit's words go
 * through the reader rule; a limit that carries a reference has no words here (null).
 */
export function scopeQualifications(model: unknown) {
  const cashflow = record(record(model).cashflow);
  // A limit is a line-level ledger entry when it is tied to a statement line: the record carries no
  // line id, so an entry whose text starts with a row label of the model's own statement, exactly,
  // then a colon. Those are drawn only in the Evidence record; no word decides it.
  const rowLabels = new Set(
    [gridOf(cashflow), gridOf(cashflow.other)].flatMap((grid) =>
      grid ? grid.rows.map(({ label }) => label) : [],
    ),
  );
  const lineLevel = (limit: string) => {
    const at = limit.indexOf(":");
    return at > 0 && rowLabels.has(limit.slice(0, at).trim());
  };
  const recorded = [...new Set(stringsIn(cashflow.limits))];
  return {
    base: basePassages(cashflow),
    limits: recorded
      .filter((limit) => !lineLevel(limit))
      .map((limit) => ({ recorded: limit, text: readerReason(limit) })),
    lineLevel: recorded.filter(lineLevel).length,
  };
}

/** The base-case qualifications `ForecastScope` promotes, as the reader sees them. */
export function baseQualifications(model: unknown) {
  return basePassages(record(record(model).cashflow)).map(({ text }) => text);
}
