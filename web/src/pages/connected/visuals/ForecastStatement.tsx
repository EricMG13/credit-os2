import { decimalMagnitude, decimalText, halfUp, readDecimal, tenTo } from "@/utils/decimalText";
import { exactValueText, formatForecastCellValue } from "./forecastCellFormat";
import { periodLabel } from "@/utils/periodLabel";
import { parsePeriod } from "@/utils/periodOrder";
import { useContext, useState } from "react";
import { ReportBands, type CreditBands } from "@/utils/creditColour";
import { Segmented } from "@/components/kit/Segmented";
import { readerText } from "../publishedReport";
import type { ForecastSelection, ForecastSource } from "../report/ForecastRecord";
import {
  ForecastGrid,
  GridQualifications,
  type GridColumn,
  type GridRow,
  type KeyRows,
} from "./ForecastGrid";
import { forecastCaseNames, gridOf, type CaseNames, type Grid } from "./legacyForecastGrid";
import { record, stringsIn, word } from "./visualData";
import { latestReported, periodPlace } from "../reportView";
import {
  analyzeScenarioPeriods,
  fiscalYear,
  isForecastPeriod,
  scenarioComparisonNotice,
} from "./scenarioPeriods";
import { orderPeriods } from "@/utils/periodOrder";
import {
  lenderChange,
  lenderSection,
  lenderSections,
  lenderTemperature,
} from "./forecastLenderRows";
import { forecastCoordinate, lenderGridOf, writtenForecastOf } from "./forecastWritten";

const families = {
  accounts: "Accounts",
  ratios: "Ratios",
  growth: "Growth rates",
  other: "Other lines",
} as const;
type Family = keyof typeof families;
type View = "selected" | "all" | "compare" | "history";
type CaseMode = "one" | "all";

function familyOf(row: Grid["rows"][number]): Family {
  const growth = /\b(?:YoY |annual )?growth$/i.test(row.label);
  if (row.kind === "money") return "accounts";
  if (row.kind === "multiple") return "ratios";
  if (row.kind === "percent") return growth ? "growth" : "ratios";
  // Early publications lack kind. Use the historic row definitions and stated cell units.
  if (growth) return "growth";
  if (row.band === "Credit metrics" || / margin$/i.test(row.label)) return "ratios";
  const values = row.cells.filter((cell) => cell.status === "value");
  if (values.length && values.every((cell) => /[%x]$/.test(word(cell.display)))) return "ratios";
  if (!row.kind) return "accounts";
  return "other";
}

function joinCases(main: Grid, other: Grid | null): Grid | null {
  if (!other) return main;
  if (
    main.rows.length !== other.rows.length ||
    main.rows.some((row, index) => {
      const peer = other.rows[index];
      return !peer || row.label !== peer.label || row.band !== peer.band || row.kind !== peer.kind;
    })
  )
    return null;
  return {
    columns: [...main.columns, ...other.columns],
    rows: main.rows.map((row, index) => ({
      ...row,
      cells: [...row.cells, ...(other.rows[index]?.cells ?? [])],
    })),
  };
}

function statementColumns(
  grid: Grid,
  selectedCase: string | undefined,
  selectedRawGroup: string | undefined,
  caseNames: CaseNames,
) {
  return grid.columns.map((column, index) => ({
    ...column,
    index,
    rawGroup: column.group,
    group: caseNames.get(column.group) ?? column.group,
    forecast:
      isForecastPeriod(column.label) ||
      /^(?:Base case|Downside\b|Upside\b)/u.test(column.group) ||
      (selectedRawGroup !== undefined
        ? column.group === selectedRawGroup
        : selectedCase !== undefined && column.group === selectedCase),
  }));
}

type StatementColumn = ReturnType<typeof statementColumns>[number];
/** A column the grid draws: one of the grid's own, or a case that publishes no column for the
 * compared year (`source` null). */
type ShownColumn = GridColumn & {
  source: StatementColumn | null;
  missing?: string;
  missingDisplay?: string;
  /** The period a source-less case column would represent in the forecast series. */
  forecast?: boolean;
};

const INTEREST_ROW = /^(?:Interest|Interest coverage(?: \(.*\))?)$/i;
const NOT_PUBLISHED = "Not published";
/** The rows a long statement opens on: the rows the model marks `total`, and the exact rows the
 * page's own measure reading charts above (net leverage, interest cover, accessible liquidity),
 * matched by row identity, never by a word in a label. */
function keyRowsOf(charted: readonly string[], lender: boolean): KeyRows {
  return {
    matches: (row) =>
      row.total ||
      charted.includes(row.label) ||
      (lender &&
        ((row.band === "P&L" && /(?:growth|margin)$/iu.test(row.label)) ||
          (row.band === "Credit stats" &&
            /^(?:(?:Total|Gross|Net) leverage|Interest coverage|FCF \/ |Cash proxy \/ )/u.test(
              row.label,
            )))),
    description: lender
      ? "Totals, growth, margins and credit measures"
      : "Totals and the leverage, cover and liquidity rows read above",
  };
}

function shownOf(column: StatementColumn, band: string, label = column.label): ShownColumn {
  const title = column.start && column.end ? `${column.start} to ${column.end}` : undefined;
  return { label, band, title, source: column };
}

/**
 * The latest reported period the grid publishes, which leads the selected case's years: the last
 * actual, year to date or last twelve months column in the one period order, never a pro forma
 * one (`latestReported`). None where that chooses none: no reported column, one period published
 * twice, or a fiscal year beside a dated period. The History view has every column.
 */
function latestActual(history: StatementColumn[]) {
  const place = (column: StatementColumn) => periodPlace(column.label);
  const latest = latestReported(history.filter(place), place)?.latest;
  return latest ? [latest] : [];
}

type Kept = ReturnType<typeof analyzeScenarioPeriods>["periods"];

/**
 * Each shown case's own forecast columns, with a "Not published" column for every year kept for
 * the comparison that another case publishes and this one does not: a year a case does not
 * publish is said, never left to be inferred from a missing column.
 */
function caseColumns(lead: StatementColumn[], kept: Kept) {
  const cases = [...new Map(lead.map((column) => [column.rawGroup, column])).values()];
  return cases.flatMap((member) => {
    const band = `Forecast · ${readerText(member.group)}`;
    const own = lead.filter(({ rawGroup }) => rawGroup === member.rawGroup);
    // A forecast year inside the case's own span that it publishes no column for, by the years
    // the period rule reads from its labels.
    const years = own.flatMap(({ label }) => fiscalYear(label) ?? []);
    const inSpan = years.length
      ? Array.from(
          { length: Math.max(...years) - Math.min(...years) + 1 },
          (_, at) => Math.min(...years) + at,
        )
          .filter((year) => !years.includes(year))
          .map((year) => ({
            period: `FY${String(year)}E`,
            groups: [] as string[],
          }))
      : [];
    const absent = [...kept, ...inSpan]
      .filter(
        ({ period, groups }, at, all) =>
          !groups.includes(member.rawGroup) &&
          !own.some(({ label }) => label === period) &&
          all.findIndex((other) => other.period === period) === at,
      )
      .map(({ period }): ShownColumn => ({
        label: period,
        band,
        source: null,
        missing: `This case publishes no ${periodLabel(period)} column.`,
        forecast: true,
      }));
    return orderPeriods(
      [...own.map((column) => shownOf(column, band)), ...absent],
      ({ label }) => label,
    ).ordered;
  });
}

function selectedView(
  selected: StatementColumn[],
  projections: StatementColumn[],
  history: StatementColumn[],
  lender = false,
) {
  const lead = selected.length ? selected : projections;
  if (!lead.length) return history.map((column) => shownOf(column, readerText(column.group)));
  const actual = lender
    ? latestActual(
        history.filter(({ label }) => {
          const parsed = parsePeriod(label);
          return parsed?.periodClass === "ltm" && !parsed.priorLtm;
        }),
      )
    : latestActual(history);
  const ltm = actual[0];
  const reported = lender
    ? [
        {
          label: "LTM A",
          band: "Actual",
          source: ltm ?? null,
          title: ltm
            ? [ltm.label, ltm.start && ltm.end ? `${ltm.start} to ${ltm.end}` : ""]
                .filter(Boolean)
                .join(" · ")
            : undefined,
          missing: "The model publishes no identifiable last-twelve-month column.",
          missingDisplay: "–",
        },
      ]
    : actual.map((column) => shownOf(column, "Actual"));
  return [...reported, ...caseColumns(lead, [])];
}

/** One column per case for one year; a case with no column for it reads "Not published". */
function compareView(projections: StatementColumn[], period: string) {
  const band = `Forecast · ${period}`;
  const cases = [...new Map(projections.map((column) => [column.rawGroup, column])).values()];
  return cases.map((member): ShownColumn => {
    const column = projections.find(
      ({ rawGroup, label }) => rawGroup === member.rawGroup && label === period,
    );
    return column
      ? shownOf(column, band, readerText(column.group))
      : { label: readerText(member.group), band, source: null, forecast: true };
  });
}

function displayedColumns(
  grid: Grid,
  selectedCase: string | undefined,
  selectedRawGroup: string | undefined,
  caseNames: CaseNames,
  requestedView: View,
  requestedPeriod: string,
  caseMode?: CaseMode,
) {
  const columns = statementColumns(grid, selectedCase, selectedRawGroup, caseNames);
  const projections = columns.filter(({ forecast }) => forecast);
  const history = columns.filter(({ forecast }) => !forecast);
  // The raw group, where the caller resolved it, identifies the case; two can share a name.
  const selected = projections.filter(({ group, rawGroup }) =>
    selectedRawGroup !== undefined ? rawGroup === selectedRawGroup : group === selectedCase,
  );
  const comparison = analyzeScenarioPeriods(
    projections.map(({ label, rawGroup, start, end }) => ({
      period: label,
      group: rawGroup,
      start,
      end,
    })),
  );
  // A period only one case publishes is not a comparison.
  const periods = comparison.periods
    .filter(({ groups }) => groups.length > 1)
    .map(({ period }) => period);
  const period = periods.includes(requestedPeriod) ? requestedPeriod : periods.at(-1);
  const views = new Map<View, ShownColumn[]>([
    ["selected", selectedView(selected, projections, history, caseMode === "one")],
  ]);
  // Every case over the years kept for the comparison, a year a case does not publish said so;
  // with no year in common nothing is compared, so no year is said to be missing either.
  const cases = new Set(projections.map(({ rawGroup }) => rawGroup));
  if (cases.size > 1 && !comparison.noSharedPeriod)
    views.set("all", caseColumns(projections, comparison.periods));
  else if (caseMode === "all") views.set("all", selectedView([], projections, history));
  if (period !== undefined) views.set("compare", compareView(projections, period));
  if (history.length)
    views.set(
      "history",
      history.map((c) => shownOf(c, readerText(c.group))),
    );
  const view = views.has(requestedView) ? requestedView : "selected";
  const shown = views.get(view) ?? [];
  return {
    canShowAll: views.has("all"),
    hasSelected: selected.length > 0,
    hasProjections: projections.length > 0,
    hasHistory: history.length > 0,
    periods,
    period,
    canCompare: period !== undefined,
    comparison,
    notice: scenarioComparisonNotice(comparison),
    view,
    shown,
  };
}

const unique = (values: string[]) => [...new Set(values)];

/** What every trace in the grid covers: exactly the columns shown, by raw group and period, and
 * the compared year's recorded span only when one year is compared. */
function gridSelection({
  view,
  shown,
  period,
  comparison,
}: ReturnType<typeof displayedColumns>): ForecastSelection {
  const visible = shown.flatMap(({ source }) => (source ? [source] : []));
  const groups = unique(visible.map(({ group }) => group));
  const cases = unique(visible.filter(({ forecast }) => forecast).map(({ group }) => group));
  const basis =
    view === "compare"
      ? comparison.periods.find((candidate) => candidate.period === period)
      : undefined;
  return {
    // The band names one case where the forecast columns are one case's, actual year or not.
    case: cases.length === 1 ? cases[0] : groups.length === 1 ? groups[0] : "",
    groups,
    rawGroups: unique(visible.map(({ rawGroup }) => rawGroup)),
    periods: basis ? [basis.period] : unique(visible.map(({ label }) => label)),
    periodStart: basis?.start || undefined,
    periodEnd: basis?.end || undefined,
  };
}

function statementCell(
  cell: Record<string, unknown> | undefined,
  kind: string | undefined,
  units: string,
) {
  if (cell?.status !== "value") return cell ?? {};
  const formatted = formatForecastCellValue({
    cell,
    kind,
    reportingUnit: word(cell.reportingUnit) || units,
    scaleThousandsToMillions: true,
    requireExplicitValueStatus: true,
  });
  return {
    ...cell,
    ...(formatted.setExactIfOmitted !== undefined ? { exact: formatted.setExactIfOmitted } : {}),
    display: formatted.display,
  };
}

function gridRows(
  grid: Grid,
  shown: ShownColumn[],
  period: string | undefined,
  units: string,
  layout: { lender: boolean; analysis: boolean; bands: CreditBands | undefined },
): GridRow[] {
  const unpublished = {
    status: "absent",
    display: NOT_PUBLISHED,
    reason: `This case publishes no ${period ?? ""} column.`,
  };
  const comparable = comparableColumns(shown, layout.analysis);
  const rows = grid.rows.map((row) => {
    const band = layout.lender ? lenderSection(row.label, row.band) : row.band;
    const comparison = trendValues(row, comparable);
    const rowUnit = row.writtenUnit ?? units;
    return {
      label: row.label,
      band,
      total: row.total,
      family: families[familyOf(row)],
      writtenRowId: row.writtenUnit ? row.id : undefined,
      trend: comparison?.trend,
      change: layout.analysis ? changeOf(row, rowUnit, comparison) : undefined,
      cells: shown.map(({ source, missing, missingDisplay }) => {
        if (!source)
          return missing
            ? { ...unpublished, reason: missing, display: missingDisplay ?? unpublished.display }
            : unpublished;
        const original = row.cells[source.index];
        const cell = statementCell(
          row.writtenUnit && original ? { reportingUnit: row.writtenUnit, ...original } : original,
          row.kind,
          rowUnit,
        );
        if (!layout.lender || cell.status !== "value") return cell;
        const exact = exactFigure(cell);
        if (exact === null) return cell;
        return {
          ...cell,
          temperature: lenderTemperature(row.label, row.kind, exact, source.forecast, layout.bands),
          signed: row.kind === "percent" && /(?:growth|change)$/iu.test(row.label) ? exact : "",
        };
      }),
    };
  });
  const rank = (band: string) => {
    const index = lenderSections.indexOf(band);
    return index === -1 ? lenderSections.length : index;
  };
  return layout.lender ? rows.sort((a, b) => rank(a.band) - rank(b.band)) : rows;
}

const DECIMAL = /^-?\d+(?:\.\d+)?$/u;

function exactFigure(cell: Record<string, unknown> | undefined): string | null {
  if (!cell || cell.status !== "value") return null;
  const value = cell.exact !== undefined ? exactValueText(cell.exact) : word(cell.display);
  return DECIMAL.test(value) ? value : null;
}

function dateShape(column: StatementColumn, year: number): string | null {
  const { start, end } = column;
  if (!start && !end) return "legacy";
  const validDate = (value: string) => {
    if (!/^\d{4}-\d{2}-\d{2}$/u.test(value)) return false;
    const date = new Date(`${value}T00:00:00Z`);
    return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
  };
  if (!validDate(start) || !validDate(end) || start > end) return null;
  const startYear = Number(start.slice(0, 4));
  const endYear = Number(end.slice(0, 4));
  if (year !== startYear && year !== endYear) return null;
  const afterEnd = new Date(`${end}T00:00:00Z`);
  afterEnd.setUTCDate(afterEnd.getUTCDate() + 1);
  if (afterEnd.toISOString().slice(0, 10) !== `${String(startYear + 1)}-${start.slice(5)}`)
    return null;
  return `${start.slice(5)}:${end.slice(5)}:${String(year - startYear)}`;
}

/** Only one series of consecutive full fiscal years on one repeated basis can supply endpoints. */
function comparableColumns(shown: ShownColumn[], analysis: boolean) {
  const projections = shown.filter(({ source, forecast }) => forecast || source?.forecast);
  const candidates = projections.length
    ? projections
    : analysis
      ? []
      : shown.filter(({ source }) => source !== null);
  const columns = candidates.flatMap(({ source }) => (source ? [source] : []));
  if (columns.length < (analysis ? 2 : 3) || columns.length !== candidates.length) return [];
  const [first] = columns;
  if (!first) return [];
  let previousYear: number | undefined;
  let shape: string | undefined;
  for (const column of columns) {
    const year = fiscalYear(column.label);
    if (
      column.rawGroup !== first.rawGroup ||
      year === null ||
      (previousYear !== undefined && year !== previousYear + 1)
    )
      return [];
    const basis = dateShape(column, year);
    if (basis === null || (shape !== undefined && shape !== basis)) return [];
    shape = basis;
    previousYear = year;
  }
  return columns;
}

function trendValues(row: Grid["rows"][number], columns: StatementColumn[]) {
  const first = columns[0]?.label;
  const last = columns.at(-1)?.label;
  if (!first || !last) return undefined;
  const cells = columns.map(({ index }) => row.cells[index]);
  if (row.writtenUnit && row.id === "cost_of_sales") {
    const costLines = new Set(
      cells.flatMap((cell) =>
        cell?.status === "value" ? [word(cell.line) || "Cost of sales"] : [],
      ),
    );
    if (costLines.size > 1) return undefined;
  }
  const values = cells.map(exactFigure);
  const count = values.filter((value) => value !== null && Number.isFinite(Number(value))).length;
  const trend =
    count >= 3 && values.every((value) => value === null || Number.isFinite(Number(value)))
      ? { values, label: `${row.label}, ${first} to ${last}` }
      : undefined;
  return { first, last, from: values[0], to: values.at(-1), trend };
}

function roundBasisFigure(written: string, kind: string | undefined): string {
  const value = readDecimal(written);
  if (!value) return written;
  const magnitude = decimalMagnitude(value.n);
  const maxPlaces =
    kind === "multiple"
      ? 2
      : kind === "percent"
        ? 3
        : kind === "money" && magnitude >= 100n * tenTo(value.places)
          ? 0
          : 2;
  if (value.places <= maxPlaces) return written;
  const cut = value.places - maxPlaces;
  const rounded = halfUp(magnitude, tenTo(cut));
  const signed = value.n < 0n ? -rounded : rounded;
  return decimalText(signed, maxPlaces, true);
}

function changeOf(
  row: Grid["rows"][number],
  units: string,
  comparison: ReturnType<typeof trendValues>,
): GridRow["change"] {
  if (!comparison?.from || !comparison.to) return undefined;
  const { first, last, from, to } = comparison;
  const change = lenderChange(from, to, row.kind, units);
  const unit = row.writtenUnit ? ` ${row.writtenUnit}` : "";
  const shownFrom = roundBasisFigure(from, row.kind);
  const shownTo = roundBasisFigure(to, row.kind);
  // The change is computed from the written values; the operands shown are rounded for display.
  const rounded =
    shownFrom !== from || shownTo !== to ? " (operands rounded; written in trace)" : "";
  return (
    change && {
      ...change,
      basis: `Computed · ${last} ${shownTo}${unit} less ${first} ${shownFrom}${unit}${rounded}`,
    }
  );
}

function ColumnControls({
  facts,
  setView,
  setPeriod,
  caseMode,
}: {
  facts: ReturnType<typeof displayedColumns>;
  caseMode?: CaseMode;
  setView: (view: View) => void;
  setPeriod: (period: string) => void;
}) {
  const { view, period, periods, hasSelected, hasProjections, hasHistory, canCompare, canShowAll } =
    facts;
  const segments = [
    caseMode === "all"
      ? { key: "all", label: "Forecast periods" }
      : {
          key: "selected",
          label: hasSelected
            ? "Selected case"
            : hasProjections
              ? "Forecast periods"
              : "Recorded periods",
        },
    ...(!caseMode && canShowAll ? [{ key: "all", label: "All cases" }] : []),
    ...(caseMode !== "one" && canCompare ? [{ key: "compare", label: "Compare one year" }] : []),
    ...(hasHistory && hasProjections ? [{ key: "history", label: "History" }] : []),
  ];
  return (
    <>
      {segments.length > 1 && (
        <Segmented
          label="Grid columns"
          segments={segments}
          current={view}
          onSelect={(key) => {
            setView(key as View);
          }}
        />
      )}
      {view === "compare" && period !== undefined && (
        <Segmented
          label="Year"
          segments={periods.map((key) => ({
            key,
            label: caseMode === undefined ? key : periodLabel(key),
          }))}
          current={period}
          onSelect={setPeriod}
        />
      )}
    </>
  );
}

function StatementView({
  grid,
  name,
  heading,
  selectedCase,
  selectedRawGroup,
  caseNames,
  limits,
  units,
  source,
  keyRows,
  caseMode,
  written = false,
}: {
  written?: boolean;
  keyRows: KeyRows;
  caseMode?: CaseMode;
  grid: Grid;
  name: string;
  /** A visible heading, only where the grid is not the tile's own. */
  heading?: string;
  selectedCase?: string;
  selectedRawGroup?: string;
  caseNames: CaseNames;
  limits: string[];
  units: string;
  source?: ForecastSource;
}) {
  const [requestedView, setView] = useState<View>(caseMode === "all" ? "all" : "selected");
  const [requestedPeriod, setPeriod] = useState("");
  const bands = useContext(ReportBands);
  const facts = displayedColumns(
    grid,
    selectedCase,
    selectedRawGroup,
    caseNames,
    requestedView,
    requestedPeriod,
    caseMode,
  );
  const selection = gridSelection(facts);
  if (written)
    selection.coordinates = facts.shown.flatMap(({ source }) =>
      source ? [forecastCoordinate({ ...source, group: source.rawGroup })] : [],
    );
  const trace =
    source &&
    ((label: string, extra: ForecastSelection) => source(label, { ...selection, ...extra }));
  // The recorded interest basis qualifies the interest rows; it is drawn once, under the grid.
  const interest = grid.rows.some(({ label }) => INTEREST_ROW.test(label))
    ? unique(limits.filter((text) => /^Base interest\b/i.test(text)))
    : [];
  const qualification = "Interest basis qualification";
  const lender = caseMode !== undefined;
  const analysis = caseMode === "one" && facts.view === "selected";
  // The one-year view's band names the compared year, so it is compacted with the headers.
  const yearBand = `Forecast · ${facts.period ?? ""}`;
  const columns = lender
    ? facts.shown.map((column) => ({
        ...column,
        label: periodLabel(column.label),
        band:
          column.band === yearBand ? `Forecast · ${periodLabel(facts.period ?? "")}` : column.band,
      }))
    : facts.shown;
  return (
    <div className="grid min-w-0 content-start gap-3">
      {heading && <h3 className="text-small font-semibold">{heading}</h3>}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <ColumnControls facts={facts} setView={setView} setPeriod={setPeriod} caseMode={caseMode} />
      </div>
      {facts.notice && (
        <p role="status" className="max-w-prose text-small text-text-secondary">
          {facts.notice}
        </p>
      )}
      <ForecastGrid
        name={name}
        columns={columns}
        rows={gridRows(grid, facts.shown, facts.period, units, { lender, analysis, bands })}
        lender={lender}
        analysis={analysis}
        keepEmptyRows={written}
        gapNotes={{
          [NOT_PUBLISHED]: "the case publishes no column for this year.",
        }}
        keyRows={keyRows}
        source={trace && ((row, writtenRowId) => trace(row, { row, writtenRowId }))}
      />
      <GridQualifications
        items={interest.map((text) => ({
          label: qualification,
          text,
          trace: trace?.(qualification, { recordedQualification: text }),
        }))}
      />
    </div>
  );
}

const isWrittenValue = (cell: unknown) => record(cell).status === "value";

export function ForecastStatement({
  model,
  selectedCase,
  selectedRawGroup,
  source,
  reportingUnits,
  caseMode,
  chartedRows = [],
}: {
  model: unknown;
  /** Display unit recovered from the matched inputs and the same run when the old grid omitted it. */
  reportingUnits?: string;
  caseMode?: CaseMode;
  /** The exact rows the page charts above the grid, by their labels as the model writes them. */
  chartedRows?: readonly string[];
  selectedCase?: string;
  /** The selected case's raw group, where the caller knows it: it decides the match. */
  selectedRawGroup?: string;
  source?: ForecastSource;
}) {
  const [pick, setPick] = useState<{ key: string; basis: string } | null>(null);
  const cashflow = record(record(model).cashflow);
  const main = gridOf(cashflow);
  const other = gridOf(cashflow.other);
  if (!main) return <p>This model has no readable calculation record.</p>;
  const grid = joinCases(main, other);
  const matches = (candidate: Grid) =>
    caseMode !== "one" ||
    selectedRawGroup === undefined ||
    candidate.columns.some(({ group }) => group === selectedRawGroup);
  const published = caseMode === undefined ? null : writtenForecastOf(cashflow.written);
  const units = word(cashflow.units) || reportingUnits || "";
  // The grid opens on the written lines only when a forecast-year cell of a written row has a
  // value; the reported column and the calculated ratios are added whatever the module wrote.
  // The analyst's pick holds until the case or the run (its id or its written lines) changes.
  const viewKey = JSON.stringify([
    selectedCase,
    selectedRawGroup,
    caseMode,
    record(model).runId,
    cashflow.written,
  ]);
  // One shown case counts only its own written columns, matched as the grid matches a case.
  const counted = (index: number) =>
    caseMode !== "one" ||
    selectedRawGroup === undefined ||
    published?.columns[index]?.group === selectedRawGroup;
  const hasWritten =
    published?.rows.some(({ cells }) =>
      cells.some((cell, index) => counted(index) && isWrittenValue(cell)),
    ) ?? false;
  // A pick made under another case or run is dropped for good, so returning there reopens afresh.
  if (pick && pick.key !== viewKey) setPick(null);
  const basis = pick?.key === viewKey ? pick.basis : hasWritten ? "written" : "calculated";
  const setBasis = (next: string) => {
    setPick({ key: viewKey, basis: next });
  };
  const written = published !== null && basis === "written";
  const mainGrid = written ? lenderGridOf(published, main, other, units) : (grid ?? main);
  const showMain = matches(mainGrid);
  const otherGrid = !written && !grid && other && matches(other) ? other : null;
  const props = {
    caseMode,
    selectedCase,
    selectedRawGroup,
    // The model's one case naming, whether its grids are drawn joined or as two statements.
    caseNames: forecastCaseNames(cashflow),
    limits: stringsIn(cashflow.limits),
    units,
    source,
    keyRows: keyRowsOf(chartedRows, caseMode !== undefined),
  };
  return (
    <div className="grid min-w-0 gap-5">
      {published && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <Segmented
            label="Model basis"
            current={basis}
            onSelect={setBasis}
            segments={[
              { key: "written", label: "Written forecast" },
              { key: "calculated", label: "Calculated model" },
            ]}
          />
          {written && (
            <p className="max-w-prose text-caption text-text-secondary">
              Credit stats use the calculated model.
            </p>
          )}
        </div>
      )}
      {showMain && (
        <StatementView
          key={JSON.stringify([selectedRawGroup, caseMode, written])}
          grid={mainGrid}
          name="Forecast grid"
          written={written}
          {...props}
        />
      )}
      {otherGrid && (
        <StatementView
          key={JSON.stringify([selectedRawGroup, caseMode])}
          grid={otherGrid}
          name={showMain ? "Other forecast cases" : "Forecast grid"}
          heading={showMain ? "Other forecast cases" : undefined}
          {...props}
        />
      )}
    </div>
  );
}
