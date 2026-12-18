import { cx } from "@/utils/cx";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { periodLabel } from "@/utils/periodLabel";
import { MissingMark } from "@/components/gap/MissingValue";
import { unitLabel } from "../../publishedReport";
import { fiscalYear, yearPrefix } from "../../visuals/scenarioPeriods";
import { ticks, type SourceTable } from "../../visuals/visualData";
import { Key } from "../overview/figureParts";
import { readFigureCell, type Cell } from "../overview/figureData";
import { PublishedSource } from "../PublishedTrace";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { readCell } from "./kit/numbers";
import { chartGapTile } from "./kit/chartGap";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { CompactGap, KeyValues, LeadFigure, statedGap, Trace } from "./parts";
import {
  chartOf,
  drawsNothing,
  leadHref,
  readerCell,
  readerCellOf,
  sectionParagraphs,
  uniqueColumnOf,
} from "./read";
import { refinancingPaths } from "./refinancingPaths";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import { ChartGap, writtenTable } from "./written";

const TITLE = "Refinancing need";
const MEASURES = ["Debt maturing", "Committed resources"] as const;
const TONE = ["bg-chart-1", "bg-chart-2"] as const;
/** The most years one axis holds; beyond it the rows are listed as written. */
const MOST_YEARS = 12;

/** A cell for a figure's reading: the figure as written, or "not supplied" with the reason. */
export const spoken = (cell: Cell) =>
  cell.value === null ? `not supplied${cell.reason ? ` (${cell.reason})` : ""}` : cell.text;

function needRows(table: SourceTable) {
  const debt = uniqueColumnOf(table, MEASURES[0]);
  const resources = uniqueColumnOf(table, MEASURES[1]);
  const period = uniqueColumnOf(table, "Period");
  const unit = uniqueColumnOf(table, "Reporting unit");
  if ([debt, resources, period, unit].includes(-1)) return null;
  const scope = table.rows.flatMap((row) => [row[debt] ?? "", row[resources] ?? ""]);
  return table.rows.map((row, at) => {
    const label = readerCell(row[period] ?? "") || "Period not stated";
    // A period the axis places: one whole year as the period rule reads it ("FY2026", "2026").
    const year = fiscalYear(label);
    const reportingUnit = row[unit]?.trim() ?? "";
    return {
      period: label,
      unit: reportingUnit,
      prefix: year === null ? "" : yearPrefix(label, year),
      year,
      line: table.rowLines?.[at] ?? table.line,
      cells: [debt, resources].map((column) =>
        readerCellOf(readFigureCell(row[column] ?? "", scope, reportingUnit)),
      ),
    };
  });
}

type NeedRow = NonNullable<ReturnType<typeof needRows>>[number];
type Slot = { label: string; year: number; row: NeedRow | null };

/**
 * One slot per year from the first stated year to the last, each with its row or none; rows not
 * labelled by a year, or by a year another row also has, go to `unplaced` as written.
 */
function yearSlots(rows: readonly NeedRow[]) {
  const byYear = new Map<number, NeedRow | null>();
  for (const row of rows) {
    if (row.year !== null) byYear.set(row.year, byYear.has(row.year) ? null : row);
  }
  const placed = [...byYear.values()].filter((row): row is NeedRow => row !== null);
  const placedRows = new Set(placed);
  const years = placed.map((row) => row.year ?? 0);
  const first = Math.min(...years);
  const span = years.length ? Math.max(...years) - first + 1 : 0;
  if (span > MOST_YEARS) return { slots: [], unplaced: [...rows] };
  const prefixes = new Set(placed.map((row) => row.prefix));
  const prefix = prefixes.size === 1 ? ([...prefixes][0] ?? "") : "";
  const slots = Array.from({ length: span }, (_, at): Slot => {
    const row = byYear.get(first + at) ?? null;
    return { label: row?.period ?? `${prefix}${String(first + at)}`, year: first + at, row };
  });
  return { slots, unplaced: rows.filter((row) => !placedRows.has(row)) };
}

const placeable = (cell: Cell) => cell.value !== null && cell.value >= 0;
const height = (value: number, top: number) =>
  `${String(Number(((value / (top || 1)) * 100).toFixed(6)))}%`;

function amountLabel(cell: Cell, unit: string) {
  const number = readCell(cell.text);
  return number.kind === "number" ? displayNumber(number.text, unit) : cell.text;
}

function Amount({ cell, unit }: { cell: Cell; unit: string }) {
  return cell.value === null ? (
    <MissingMark />
  ) : (
    <span className="font-mono whitespace-nowrap text-text-primary tabular-nums">
      {amountLabel(cell, unit)}
    </span>
  );
}

/** The need on a year axis: two columns per year from one zero, the scale on the left. */
function YearAxis({
  slots,
  top,
  scale,
  unit,
}: {
  slots: Slot[];
  unit: string;
  top: number;
  scale: { value: number; label: string }[];
}) {
  const columns = { gridTemplateColumns: `repeat(${String(slots.length)}, minmax(0, 1fr))` };
  // The years with no row share one explanation; each keeps its place on the axis.
  const empty = slots.filter((slot) => !slot.row);
  const barWidth = slots.length <= 4 ? "sm:w-5" : "sm:w-4";
  return (
    <div
      aria-hidden="true"
      className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2"
      style={slots.length >= 4 ? { minWidth: slots.length * 64 + 44 } : undefined}
    >
      <div className="relative h-40 min-w-8">
        {scale.map((tick) => (
          <span
            key={tick.value}
            className="absolute right-0 translate-y-1/2 font-mono text-caption text-text-small-strong tabular-nums"
            style={{ bottom: height(tick.value, top) }}
          >
            {tick.label}
          </span>
        ))}
      </div>
      <div className="relative h-40 border-b border-connector">
        {scale.map((tick) => (
          <span
            key={tick.value}
            className="absolute inset-x-0 h-px bg-border-hairline"
            style={{ bottom: height(tick.value, top) }}
          />
        ))}
        <div className="absolute inset-0 grid" style={columns}>
          {slots.map((slot) => (
            <div
              key={slot.year}
              data-slot={slot.label}
              className="flex items-end justify-center gap-1"
            >
              {slot.row?.cells.map((cell, at) =>
                placeable(cell) ? (
                  <span
                    key={MEASURES[at]}
                    data-bar={cell.text}
                    className={cx("w-3 min-h-0.5 rounded-t-ds-xs", barWidth, TONE[at])}
                    style={{ height: height(cell.value ?? 0, top) }}
                  />
                ) : (
                  cell.value === null &&
                  statedGap(cell.text) && (
                    <span
                      key={MEASURES[at]}
                      data-gap
                      className={cx(
                        "h-3 w-3 rounded-t-ds-xs border border-b-0 border-dashed border-border-gap",
                        barWidth,
                      )}
                    />
                  )
                ),
              )}
            </div>
          ))}
        </div>
      </div>
      <span />
      <div className="grid pt-1.5" style={columns}>
        {slots.map((slot) => (
          <div key={slot.year} className="flex min-w-0 flex-col items-center gap-0.5 text-center">
            <span
              className={cx(
                "font-mono text-caption tabular-nums",
                slot.row ? "font-medium text-text-primary" : "text-text-small-strong",
              )}
            >
              {periodLabel(slot.label)}
            </span>
            {slot.row?.cells.map((cell, at) =>
              placeable(cell) ? (
                <span
                  key={MEASURES[at]}
                  data-figure
                  className="flex items-center gap-1 font-mono text-caption whitespace-nowrap text-text-primary tabular-nums"
                >
                  <span className={cx("size-1.5 flex-none rounded-ds-xs", TONE[at])} />
                  {amountLabel(cell, unit)}
                </span>
              ) : null,
            )}
          </div>
        ))}
      </div>
      {empty.length > 0 && (
        <>
          <span />
          <p className="pt-1.5 text-caption text-text-small-strong">
            No row stated for {empty.map((slot) => periodLabel(slot.label)).join(", ")}
          </p>
        </>
      )}
    </div>
  );
}

/** A row's missing amounts and exact source are kept together. */
function Undrawn({
  slots,
  unplaced,
  href,
}: {
  slots: Slot[];
  unplaced: NeedRow[];
  href: (line: number) => string;
}) {
  const missing = slots.flatMap(({ row }) =>
    row && row.cells.some((cell) => !placeable(cell)) ? [row] : [],
  );
  return (
    <>
      {missing.length > 0 && (
        <ul aria-label="Amounts without bars" className="flex flex-col gap-1">
          {missing.map((row) => (
            <li
              key={row.line}
              className="flex min-w-0 items-center justify-between gap-2 text-caption text-text-small-strong"
            >
              <span className="flex flex-wrap gap-x-3 gap-y-0.5">
                <span>{periodLabel(row.period)}</span>
                {row.cells.map((cell, at) =>
                  placeable(cell) ? null : (
                    <span key={MEASURES[at]} className="inline-flex items-center gap-1">
                      {MEASURES[at]} <Amount cell={cell} unit={row.unit} />
                    </span>
                  ),
                )}
              </span>
              <Trace href={href(row.line)} name={row.period} />
            </li>
          ))}
        </ul>
      )}
      {unplaced.length > 0 && (
        <div className="flex min-w-0 flex-col gap-2 border-t border-border-hairline pt-3">
          <h4 className="text-small font-medium text-text-primary">Other periods</h4>
          <ul aria-label="Rows not placed by year" className="flex flex-col gap-2">
            {unplaced.map((row) => (
              <li key={row.line} className="flex min-w-0 items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-small font-medium wrap-anywhere text-text-primary">
                    {periodLabel(row.period)}
                  </p>
                  <KeyValues
                    items={MEASURES.map((key, at) => ({
                      key,
                      value: row.cells[at] ? (
                        <Amount cell={row.cells[at]} unit={row.unit} />
                      ) : (
                        <MissingMark />
                      ),
                    }))}
                  />
                </div>
                <Trace href={href(row.line)} name={row.period} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

const NO_NEED = "This page could not read the refinancing need.";

function needSlot(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const chart = chartOf(entry, TITLE);
  const href = leadHref(lead);
  if (chart.state === "absent") return slotPassages(lead, ["chart data: refinancing need"]);
  if (chart.state === "gap") {
    return chartGapTile(entry, TITLE, chart.reason, href);
  }
  const rows = chart.state === "ready" ? needRows(chart.table) : null;
  const sectionLines = slotSections(entry, [chart.table.line]);
  if (!rows?.length)
    return {
      presentation: "tile",
      indicator: "gap",
      sectionLines,
      content: (
        <ChartGap
          chart={chart}
          span={12}
          label={TITLE}
          title={TITLE}
          href={href}
          unread={NO_NEED}
          absent={NO_NEED}
        />
      ),
    };
  const units = new Set(rows.map((row) => moneyCode(row.unit) ?? row.unit.toLowerCase()));
  const oneUnit = units.size === 1 && !units.has("");
  const unit = oneUnit ? (rows[0]?.unit ?? "") : "";
  const { slots, unplaced } = oneUnit ? yearSlots(rows) : { slots: [], unplaced: [] };
  const scale = ticks(
    slots.flatMap(
      ({ row }) => row?.cells.flatMap((cell) => (placeable(cell) ? [cell.value] : [])) ?? [],
    ),
  );
  const statement = (period: string, [debt, resources]: NeedRow["cells"]) =>
    `${period}: debt maturing ${debt ? spoken(debt) : "not supplied"}, committed resources ${resources ? spoken(resources) : "not supplied"}.`;
  // Years on the axis read in order, a year with no row as "no row stated"; other rows follow.
  const readings = slots.length
    ? [
        // A year whose rows were all set aside as repeated is spoken for by those rows below.
        ...slots.flatMap(({ row, label, year }) =>
          row
            ? [statement(row.period, row.cells)]
            : unplaced.some((other) => other.year === year)
              ? []
              : [`${label}: no row stated.`],
        ),
        ...unplaced.map((row) => statement(row.period, row.cells)),
      ]
    : rows.map((row) => statement(row.period, row.cells));
  const reading = `Debt maturing against committed resources in ${unitLabel(unit)}. ${readings.join(" ")}`;
  const notes = sectionParagraphs(entry, "Chart data: refinancing need").flatMap(({ text }) =>
    text ? [text] : [],
  );
  return {
    presentation: "tile",
    sectionLines,
    indicator: oneUnit ? undefined : "gap",
    content: (
      <LeadFigure
        span={12}
        label={TITLE}
        title={TITLE}
        basis={unit ? unitLabel(unit) : undefined}
        legend={
          oneUnit && (
            <>
              <Key tone="primary">Debt maturing</Key>
              <Key tone="secondary">Committed resources</Key>
            </>
          )
        }
        trace={
          <PublishedSource
            href={href(chart.table.line)}
            name={TITLE}
            context={
              notes.length
                ? { heading: TITLE, statement: "", details: [], notes: { limitations: notes } }
                : undefined
            }
          >
            View source
          </PublishedSource>
        }
        figure={
          oneUnit ? (
            <div className="flex min-w-0 flex-col gap-3">
              {slots.length > 0 && (
                <div
                  role="region"
                  aria-label="Year chart"
                  // A long year axis scrolls within the chart and is reachable by keyboard.
                  // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  tabIndex={0}
                  className="min-w-0 overflow-x-auto p-1"
                >
                  <div role="img" aria-label={reading}>
                    <YearAxis
                      slots={slots}
                      scale={scale}
                      top={scale.at(-1)?.value ?? 0}
                      unit={unit}
                    />
                  </div>
                </div>
              )}
              <Undrawn slots={slots} unplaced={unplaced} href={href} />
            </div>
          ) : (
            <CompactGap>
              {units.has("")
                ? "A reporting unit was not stated for every row."
                : "The amounts are stated in more than one unit."}
            </CompactGap>
          )
        }
        table={writtenTable(chart.table, href)}
      />
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  { id: "need", size: "table", label: "Need", title: TITLE, read: needSlot },
  {
    id: "lme-paths",
    size: "list",
    label: "Paths",
    title: "Liability-management paths",
    read: refinancingPaths,
  },
  {
    id: "refinancing-dates",
    size: "list",
    label: "Dates",
    title: "Refinancing dates",
    read: (lead) => datedSlot(lead, "Refinancing", "Refinancing dates"),
  },
];

export const RefinancingLead = withDraws(() => null, ["figures", "events"]);
RefinancingLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
