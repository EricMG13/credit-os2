import type { ReactNode } from "react";
import { BulletChart } from "@/components/chart/BulletChart";
import { ColumnsChart } from "@/components/chart/ColumnsChart";
import { DumbbellChart } from "@/components/chart/DumbbellChart";
import { RangeStripChart } from "@/components/chart/RangeStripChart";
import { ScatterPlot } from "@/components/chart/ScatterPlot";
import { StackChart } from "@/components/chart/StackChart";
import { TrendChart } from "@/components/chart/TrendChart";
import { WaterfallChart, type WaterfallStep } from "@/components/chart/WaterfallChart";
import { atPositions, periodPositions } from "@/components/chart/seriesData";
import { writtenUnit } from "../publishedReport";
import { STATED_GAP_CELL, statedGapWords } from "../statedGap";
import { CELL_IN_EVIDENCE, readerCell } from "../report/leads/read";
import {
  amount,
  bounds,
  cellAmount,
  chartTable,
  distinct,
  items,
  rangeTicks,
  signedTicks,
  word,
  type Refuse,
  type SourceTable,
} from "./visualData";

export interface Frame {
  title: string;
  note?: string;
  actions?: ReactNode;
  /** The title's heading level; h4 unless the figure sits directly under an h2. */
  as?: "h3" | "h4";
}

type Descriptor = Record<string, unknown>;

const NO_COLUMNS = "its table does not hold the columns the chart names";
const UNREADABLE_FIGURE = "a figure in its table cannot be read as a number";
const MIXED_UNITS = "its figures are not all stated in the chart’s unit";
const REPEATED_LABEL = "a row label in its table is blank or repeated";
const REPEATED_NAME = "two of its columns have the same name or none";
const NO_FIGURE = "its table states no figure to plot";

function indices(table: SourceTable, values: unknown[]): number[] | null {
  const result: number[] = [];
  for (const index of values) {
    if (
      typeof index !== "number" ||
      !Number.isInteger(index) ||
      index < 0 ||
      index >= table.headers.length - 2
    )
      return null;
    result.push(index);
  }
  return result;
}

/** The numbers of cells that state one measure in one unit, each read with the others. */
function scopeAmounts(cells: string[], unit?: string) {
  return cells.map((cell) => cellAmount(cell, cells, unit));
}

/** One column's numbers: a period series, a bridge, a yield curve or a recovery column. */
function columnAmounts(table: SourceTable, column: number) {
  const cells = table.rows.map((row) => row[column] ?? "");
  return cells.map((cell, index) => cellAmount(cell, cells, table.rows[index]?.at(-2)));
}

/** One row's numbers in `columns`: a bullet, range or paired row has its own measure and unit. */
function rowAmounts(row: string[], columns: number[]) {
  return scopeAmounts(
    columns.map((column) => row[column] ?? ""),
    row.at(-2),
  );
}

function chartCells(table: SourceTable, columns: number[]) {
  return columns.every((index) =>
    table.rows.every((row) => {
      const cell = row[index] ?? "";
      return amount(cell, row.at(-2)) !== null || STATED_GAP_CELL.test(cell);
    }),
  );
}

function unitsMatch(table: SourceTable, unit: string, columns: number[]) {
  return (
    Boolean(unit) &&
    table.rows.every((row) =>
      columns.every(
        (column) => amount(row[column] ?? "", row.at(-2)) === null || row.at(-2) === unit,
      ),
    )
  );
}

/** Why `columns` cannot be plotted as figures in the chart’s unit; empty when they can. */
function figureCause(table: SourceTable, descriptor: Descriptor, columns: number[]) {
  if (!chartCells(table, columns)) return UNREADABLE_FIGURE;
  return unitsMatch(table, word(descriptor.unit), columns) ? "" : MIXED_UNITS;
}

/** A period table's rows in the one period order, each row whole: its cells and its source line.
 * A Period cell that order cannot place stays last, as authored; the chart names it. */
function inPeriodOrder(table: SourceTable): SourceTable {
  const { order } = periodPositions(table.rows.map((row) => row[0] ?? ""));
  return {
    ...table,
    rows: atPositions(table.rows, order),
    rowLines: table.rowLines && atPositions(table.rowLines, order),
  };
}

function periods(authored: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const table = inPeriodOrder(authored);
  const columns = indices(table, items(descriptor.columns));
  if (table.headers[0] !== "Period" || !columns?.length || columns.includes(0))
    return refuse(NO_COLUMNS);
  const cause = figureCause(table, descriptor, columns);
  if (cause) return refuse(cause);
  const groups = table.rows.map((row) => row[0] ?? "");
  const series = columns.map((column) => {
    const values = columnAmounts(table, column);
    return {
      name: table.headers[column] ?? "",
      values,
      labels: table.rows.map((row, i) => (values[i] === null ? null : (row[column] ?? null))),
    };
  });
  const values = series.flatMap((entry) => entry.values);
  if (!distinct(groups)) return refuse(REPEATED_LABEL);
  if (!distinct(series.map((entry) => entry.name))) return refuse(REPEATED_NAME);
  if (values.every((value) => value === null)) return refuse(NO_FIGURE);
  return (
    <TrendChart
      {...frame}
      periods={groups}
      series={series}
      yTicks={signedTicks(values, true)}
      table={series.map((entry, at) => ({
        name: entry.name,
        cells: table.rows.map((row) => row[columns[at] ?? 0] || null),
      }))}
      detailTable={chartTable(table)}
    />
  );
}

/** The decimal places a drawn number states; `String` gives the shortest text that reads back as it. */
function decimalPlaces(value: number) {
  const [mantissa = "", exponent = "0"] = String(Math.abs(value)).split("e");
  return Math.max(0, (mantissa.split(".")[1]?.length ?? 0) - Number(exponent));
}

function waterfallSteps(
  table: SourceTable,
  column: number,
  refuse: Refuse,
): WaterfallStep[] | null {
  const labels = table.rows.map((row) => row[0] ?? "");
  if (!distinct(labels)) return refuse(REPEATED_LABEL);
  const amounts = columnAmounts(table, column);
  // The running sum is kept in whole counts of the table's smallest stated decimal unit, so the
  // closing equality is exact on the amounts as written, not on binary floats.
  const places = Math.max(0, ...amounts.map((value) => (value == null ? 0 : decimalPlaces(value))));
  const scale = 10 ** places;
  let running = 0;
  const steps: WaterfallStep[] = [];
  for (const [index, row] of table.rows.entries()) {
    const value = amounts[index];
    const result = waterfallStep(
      row,
      column,
      value == null ? value : Math.round(value * scale),
      labels[index],
      index,
      running,
      table.rows.length,
      refuse,
    );
    if (!result) return null;
    steps.push({ ...result.step, from: result.step.from / scale, to: result.step.to / scale });
    running = result.running;
  }
  return steps;
}

/** `amount`, `running`, `from` and `to` are whole counts of the table's smallest decimal unit. */
function waterfallStep(
  row: string[],
  column: number,
  amount: number | null | undefined,
  label: string | undefined,
  index: number,
  running: number,
  count: number,
  refuse: Refuse,
) {
  if (amount == null) return refuse("a step in its table states no amount that can be read");
  const last = index === count - 1;
  const total = index === 0 || last;
  const from = total ? 0 : running;
  const to = total ? amount : running + amount;
  if (!Number.isSafeInteger(to)) return refuse("a figure is too large to add up exactly");
  if (!validWaterfallTotal(last, running, amount))
    return refuse("its steps do not add up to the stated closing total");
  if (to < 0) return refuse("its running total falls below zero, which this chart cannot show");
  return {
    step: {
      label: label ?? "",
      kind: total ? ("total" as const) : amount < 0 ? ("down" as const) : ("up" as const),
      from,
      to,
      text: row[column] ?? "",
    },
    running: to,
  };
}

function validWaterfallTotal(last: boolean, running: number, value: number) {
  return !last || running === value;
}

function waterfall(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const column = indices(table, [descriptor.amount])?.[0];
  if (column === undefined || table.headers[0] !== "Step") return refuse(NO_COLUMNS);
  if (table.rows.length < 2) return refuse("its table has no opening and closing step");
  if (!unitsMatch(table, word(descriptor.unit), [column])) return refuse(MIXED_UNITS);
  const steps = waterfallSteps(table, column, refuse);
  if (!steps) return null;
  return (
    <WaterfallChart
      {...frame}
      steps={steps}
      yTicks={signedTicks(
        [0, ...steps.flatMap((step) => (step.kind === "missing" ? [] : [step.from, step.to]))],
        true,
      )}
      legend={{ total: "Total", up: "Increase", down: "Decrease" }}
      table={chartTable(table)}
    />
  );
}

function sharedPeriods(table: SourceTable, priorPeriod: number, currentPeriod: number) {
  const earlier = table.rows[0]?.[priorPeriod] ?? "";
  const later = table.rows[0]?.[currentPeriod] ?? "";
  const valid =
    earlier !== later &&
    [earlier, later].every((item) => item && !STATED_GAP_CELL.test(item)) &&
    table.rows.every((row) => row[priorPeriod] === earlier && row[currentPeriod] === later);
  return { names: valid ? ([earlier, later] as [string, string]) : null, labels: [earlier, later] };
}

function pairedDumbbell(
  table: SourceTable,
  frame: Frame,
  names: [string, string],
  labels: string[],
  pairs: (number | null)[][],
  values: (number | null)[],
  prior: number,
  current: number,
  priorPeriod: number,
  currentPeriod: number,
) {
  return (
    <DumbbellChart
      {...frame}
      names={names}
      axis={bounds(values)}
      rows={table.rows.map((row, i) => ({
        label: labels[i] ?? "",
        from: pairs[i]?.[0] ?? null,
        to: pairs[i]?.[1] ?? null,
        text: `${row[priorPeriod] ?? ""} ${row[prior] ?? ""} → ${row[currentPeriod] ?? ""} ${row[current] ?? ""}`,
      }))}
      table={chartTable(table)}
    />
  );
}

function pairedColumns(
  table: SourceTable,
  frame: Frame,
  names: [string, string],
  labels: string[],
  pairs: (number | null)[][],
  labelColumn: number,
  columns: [number, number],
  values: (number | null)[],
) {
  const [prior, current] = columns;
  const series = columns.map((column, at) => {
    const cells = table.rows.map((row) => row[column] ?? "");
    const positions = pairs.map((pair) => pair[at] ?? null);
    return {
      name: names[at] ?? "",
      values: positions,
      labels: cells.map((text, index) => (positions[index] === null ? null : text)),
    };
  });
  return (
    <ColumnsChart
      {...frame}
      groups={labels}
      series={series}
      yTicks={signedTicks(values, true)}
      table={{
        head: [table.headers[labelColumn] ?? "", ...names],
        rows: table.rows.map((row, at) => ({
          label: labels[at] ?? "",
          cells: [row[prior] || null, row[current] || null],
        })),
      }}
      detailTable={chartTable(table)}
    />
  );
}

function paired(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const slots = indices(table, [
    descriptor.label,
    ...items(descriptor.periods),
    descriptor.prior,
    descriptor.current,
  ]);
  if (slots?.length !== 5) return refuse(NO_COLUMNS);
  const [label = 0, priorPeriod = 1, currentPeriod = 3, prior = 2, current = 4] = slots;
  if (!chartCells(table, [prior, current])) return refuse(UNREADABLE_FIGURE);
  const labels = table.rows.map((row) => row[label] ?? "");
  if (!distinct(labels)) return refuse(REPEATED_LABEL);
  const same = sharedPeriods(table, priorPeriod, currentPeriod);
  const names: [string, string] = same.names
    ? [same.names[0], same.names[1]]
    : [table.headers[prior] ?? "", table.headers[current] ?? ""];
  if (!distinct(names)) return refuse(REPEATED_NAME);
  const pairs = table.rows.map((row) => rowAmounts(row, [prior, current]));
  const values = pairs.flat();
  if (values.every((value) => value === null)) return refuse(NO_FIGURE);
  const sharedUnit = unitsMatch(table, word(descriptor.unit), [prior, current]);
  if (
    descriptor.kind === "dumbbell" &&
    sharedUnit &&
    table.rows.every(
      (row) => amount(row[prior] ?? "") !== null || amount(row[current] ?? "") !== null,
    )
  ) {
    return pairedDumbbell(
      table,
      frame,
      names,
      labels,
      pairs,
      values,
      prior,
      current,
      priorPeriod,
      currentPeriod,
    );
  }
  if (!sharedUnit) return refuse(MIXED_UNITS);
  if (!same.names) return refuse("its rows do not all compare the same two periods");
  if (values.some((value) => value !== null && value < 0))
    return refuse("a figure is below zero, which these columns cannot show");
  return pairedColumns(table, frame, names, labels, pairs, label, [prior, current], values);
}

function range(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const slots = indices(table, [
    descriptor.label,
    descriptor.issuer,
    descriptor.low,
    descriptor.median,
    descriptor.high,
  ]);
  if (slots === null) return refuse(NO_COLUMNS);
  const [label = 0, issuer = 1, low = 2, median = 3, high = 4] = slots;
  const amounts = table.rows.map((row) => rowAmounts(row, [issuer, low, median, high]));
  if (!chartCells(table, [issuer, low, median, high])) return refuse(UNREADABLE_FIGURE);
  if (amounts.flat().every((value) => value === null)) return refuse(NO_FIGURE);
  if (!distinct(table.rows.map((row) => row[label] ?? ""))) return refuse(REPEATED_LABEL);
  return (
    <RangeStripChart
      {...frame}
      rangeLabel={`${table.headers[low] ?? ""} to ${table.headers[high] ?? ""}`}
      emphasised={0}
      rows={table.rows.map((row, at) => {
        const [issuerValue = null, lower = null, medianValue = null, upper = null] =
          amounts[at] ?? [];
        const marker = (i: number, value: number | null) => ({
          name: table.headers[i] ?? "",
          value,
          text: value === null ? null : (row[i] ?? null),
        });
        const markers = [marker(issuer, issuerValue), marker(median, medianValue)];
        return {
          label: row[label] ?? "",
          rangeText: `${row[low] ?? ""} to ${row[high] ?? ""} · ${row.at(-2) ?? ""}`,
          range:
            lower === null || upper === null || lower > upper ? null : { low: lower, high: upper },
          markers,
          axis: bounds([lower, upper, issuerValue, medianValue]),
        };
      })}
      table={chartTable(table)}
    />
  );
}

function maturityDate(text: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  const date = Date.parse(text);
  return Number.isFinite(date) && new Date(date).toISOString().slice(0, 10) === text ? date : null;
}

function scatter(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const slots = indices(table, [descriptor.label, descriptor.date, descriptor.yield]);
  if (slots === null) return refuse(NO_COLUMNS);
  const [label = 0, date = 1, yieldAt = 2] = slots;
  const cause = figureCause(table, descriptor, [yieldAt]);
  if (cause) return refuse(cause);
  const yields = columnAmounts(table, yieldAt);
  const points = table.rows.map((row, at) => {
    const x = maturityDate(row[date] ?? "");
    const y = yields[at] ?? null;
    return {
      name: row[label] ?? "",
      x,
      y,
      xText: x === null ? null : (row[date] ?? null),
      yText: y === null ? null : (row[yieldAt] ?? null),
    };
  });
  if (!distinct(points.map((point) => point.name))) return refuse(REPEATED_LABEL);
  if (!points.some((point) => point.x !== null && point.y !== null))
    return refuse("no row in its table states both a readable date and a figure");
  const xTitle = table.headers[date] ?? "";
  const yTitle = table.headers[yieldAt] ?? "";
  const allDates = points.map((point) => point.x);
  const dateTicks =
    new Set(allDates).size === 1 && allDates[0] != null
      ? [allDates[0] - 86_400_000, allDates[0], allDates[0] + 86_400_000]
      : rangeTicks(allDates).map((tick) => tick.value);
  return (
    <ScatterPlot
      {...frame}
      points={points}
      othersName={table.headers[label] ?? ""}
      x={{
        title: xTitle,
        short: xTitle,
        ticks: dateTicks.map((value) => ({
          value,
          label: new Date(value).toISOString().slice(0, 10),
        })),
      }}
      y={{ title: yTitle, short: yTitle, ticks: rangeTicks(points.map((point) => point.y)) }}
      table={{
        head: [table.headers[label] ?? "", xTitle, yTitle],
        rows: points.map(({ name, xText, yText }) => ({ label: name, cells: [xText, yText] })),
      }}
      detailTable={chartTable(table)}
    />
  );
}

function stack(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const slots = indices(table, [descriptor.label, descriptor.amount]);
  if (slots === null) return refuse(NO_COLUMNS);
  const [label = 0, column = 3] = slots;
  const cause = figureCause(table, descriptor, [column]);
  if (cause) return refuse(cause);
  // Every facility is a part, in rank order. One without a balance above zero is a legend row and
  // draws no segment, so the key names each colour and every facility left out of the plot.
  const values = columnAmounts(table, column);
  const parts = table.rows.map((row, i) => ({
    name: row[label] ?? "",
    value: values[i] ?? null,
    text: row[column] ?? "",
  }));
  if (!distinct(parts.map((part) => part.name))) return refuse(REPEATED_LABEL);
  if (parts.some((part) => (part.value ?? 0) < 0))
    return refuse("a figure is below zero, which a stacked total cannot show");
  if (!parts.some((part) => (part.value ?? 0) > 0))
    return refuse("its table states no figure above zero to stack");
  return (
    <StackChart
      {...frame}
      parts={parts}
      table={chartTable(table, [label, column])}
      detailTable={chartTable(table)}
    />
  );
}

/** The module's own words for a threshold it stated as a gap; undefined for `Not supplied:` (the default label) and for a figure. */
function thresholdGap(target: number | null, cell: string) {
  const gap = target === null ? statedGapWords(cell) : null;
  if (!gap || /^not supplied$/i.test(gap.words)) return undefined;
  // The reader rule as the bridge applies it: a citation stays in Evidence, only readable words stay.
  const reason = readerCell(gap.reason);
  const words = gap.words.toLowerCase();
  return reason === CELL_IN_EVIDENCE
    ? `Threshold ${words}; the reason is recorded in Evidence.`
    : `Threshold ${words}: ${reason}`;
}

function screenBulletThresholds(
  table: SourceTable,
  threshold: number,
  rows: { target: number | null }[],
) {
  if (table.evidenceInDrawer !== true) return table.rows;
  return table.rows.map((sourceRow, index) => {
    const row = [...sourceRow];
    const gap = rows[index]?.target === null ? statedGapWords(row[threshold] ?? "") : null;
    if (gap) {
      const reason = readerCell(gap.reason);
      row[threshold] =
        reason === CELL_IN_EVIDENCE
          ? `${gap.words}; the reason is recorded in Evidence.`
          : `${gap.words}: ${reason}`;
    }
    return row;
  });
}

function bullet(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const labels = indices(table, items(descriptor.label));
  const slots = indices(table, [descriptor.current, descriptor.threshold, descriptor.direction]);
  if (!labels?.length || slots === null) return refuse(NO_COLUMNS);
  const [current = 2, threshold = 1, direction = 4] = slots;
  if (!chartCells(table, [current, threshold])) return refuse(UNREADABLE_FIGURE);
  const rows = table.rows.map((row) => {
    const [value = null, target = null] = rowAmounts(row, [current, threshold]);
    const unit = row.at(-2) ?? "";
    const label = labels.map((index) => row[index] ?? "").join(" · ");
    return {
      label,
      value,
      target,
      targetGap: thresholdGap(target, row[threshold] ?? ""),
      axisMin: Math.min(0, value ?? 0, target ?? 0),
      axisMax: Math.max(0, value ?? 0, target ?? 0) || 1,
      // A stated gap has no figure to carry a unit; its words and reason are drawn in the Threshold sentence.
      sub:
        target === null && statedGapWords(row[threshold] ?? "")
          ? (row[direction] ?? "")
          : `${row[direction] ?? ""} ${writtenUnit(row[threshold] ?? "", unit)}`,
      text: value === null ? null : (row[current] ?? null),
    };
  });
  if (rows.every((row) => row.target === null)) return refuse("its table states no threshold");
  if (!distinct(rows.map((row) => row.label))) return refuse(REPEATED_LABEL);
  const tableRows = screenBulletThresholds(table, threshold, rows);
  const source = chartTable({ ...table, rows: tableRows });
  return (
    <BulletChart
      {...frame}
      rows={rows}
      table={{
        ...source,
        rows: source.rows.map((row, index) => ({ ...row, label: rows[index]?.label ?? row.label })),
      }}
    />
  );
}

function recovery(table: SourceTable, descriptor: Descriptor, frame: Frame, refuse: Refuse) {
  const slots = indices(table, [descriptor.label, descriptor.scenario, descriptor.recovery]);
  if (slots === null) return refuse(NO_COLUMNS);
  const [label = 0, scenario = 1, column = 3] = slots;
  const cause = figureCause(table, descriptor, [column]);
  if (cause) return refuse(cause);
  const groups = [...new Set(table.rows.map((row) => row[label] ?? ""))];
  const names = [...new Set(table.rows.map((row) => row[scenario] ?? ""))];
  const sourceRows = new Map(groups.map((group) => [group, new Map<string, string[]>()]));
  for (const row of table.rows) {
    const byScenario = sourceRows.get(row[label] ?? "");
    const name = row[scenario] ?? "";
    if (byScenario?.has(name)) return refuse("its table states one scenario twice for a row");
    byScenario?.set(name, row);
  }
  const scope = table.rows.map((row) => row[column] ?? "");
  const series = names.map((name) => {
    const found = groups.map((group) => sourceRows.get(group)?.get(name));
    const texts = found.map((row) => row?.[column] ?? "");
    const values = found.map((row) =>
      row === undefined ? null : cellAmount(row[column] ?? "", scope, row.at(-2)),
    );
    return { name, values, labels: texts.map((value, i) => (values[i] === null ? null : value)) };
  });
  const values = series.flatMap((entry) => entry.values);
  if (!distinct(groups) || !distinct(names)) return refuse("a row or scenario label is blank");
  if (values.every((value) => value === null)) return refuse(NO_FIGURE);
  if (values.some((value) => value !== null && value < 0))
    return refuse("a figure is below zero, which these columns cannot show");
  return (
    <ColumnsChart
      {...frame}
      groups={groups}
      series={series}
      yTicks={signedTicks(values, true)}
      table={{
        head: [table.headers[label] ?? "", ...names],
        rows: groups.map((group) => ({
          label: group,
          cells: names.map((name) => sourceRows.get(group)?.get(name)?.[column] || null),
        })),
      }}
      detailTable={chartTable(table)}
    />
  );
}

export function publishedChart(
  table: SourceTable,
  descriptor: Descriptor,
  frame: Frame,
  refuse: Refuse = () => null,
) {
  if (table.headers.at(-2) !== "Reporting unit" || table.headers.at(-1) !== "Basis and limitation")
    return refuse("its table lacks the closing reporting unit and basis columns");
  switch (descriptor.kind) {
    case undefined:
      return periods(table, descriptor, frame, refuse);
    case "waterfall":
      return waterfall(table, descriptor, frame, refuse);
    case "grouped":
    case "dumbbell":
      return paired(table, descriptor, frame, refuse);
    case "limits":
      // Numeric roles alone do not attest the mandate, exposure date or NAV basis.
      return null;
    case "range":
      return range(table, descriptor, frame, refuse);
    case "scatter":
      return scatter(table, descriptor, frame, refuse);
    case "stack":
      return stack(table, descriptor, frame, refuse);
    case "bullet":
      return bullet(table, descriptor, frame, refuse);
    case "recovery":
      return recovery(table, descriptor, frame, refuse);
    default:
      return refuse("this page has no chart of the kind it names");
  }
}
