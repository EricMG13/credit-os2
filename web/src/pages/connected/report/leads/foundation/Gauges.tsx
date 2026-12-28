import { MetricTile } from "@/components/kit/MetricTile";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { basisTag } from "@/utils/basisTag";
import { deskBands, temperatureMark } from "@/utils/creditColour";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel, writtenPeriodName } from "@/utils/periodLabel";
import { moneyCode } from "@/utils/moneyNotation";
import { evidencePath, type OutputEntry } from "../../../publishedReport";
import { periodPlace, latestReported } from "../../../reportView";
import { changeText, tone } from "../../../signal";
import { PublishedSource } from "../../PublishedTrace";
import { changeBetween } from "../kit/changes";
import { columnOf, tableUnder } from "../kit/tables";
import { readCell } from "../kit/numbers";
import type { LeadProps } from "../types";

const NET = {
  field: "net leverage",
  label: "Net leverage",
  chart: "Chart data: leverage",
  column: "Net debt / EBITDA",
  temperature: "netLeverage",
  change: "net_leverage",
} as const;

const FIELDS = [
  {
    field: "gross leverage",
    label: "Total leverage",
    chart: "Chart data: leverage",
    column: "Total debt / EBITDA",
    temperature: "grossLeverage",
    change: "leverage",
  },
  NET,
  {
    field: "interest cover",
    label: "Interest cover",
    chart: "Chart data: interest cover",
    column: "EBITDA / cash interest",
    temperature: "interestCover",
    change: "interestCover",
  },
  {
    field: "cash",
    label: "Cash",
    chart: "Chart data: liquidity",
    column: "Cash",
    temperature: null,
    change: "cash",
  },
] as const;

/** The credit gauge the module page does not draw: Overview's Undrawn facilities. Read like the four. */
const UNDRAWN = {
  field: "undrawn committed facilities",
  label: "Undrawn facilities",
  chart: "Chart data: liquidity",
  column: "Undrawn committed facilities",
  temperature: null,
  change: "undrawn",
} as const;

type Field = (typeof FIELDS)[number] | typeof UNDRAWN;

function points(entry: OutputEntry, field: Field, typed: boolean) {
  const table = tableUnder(entry, typed ? "Coverage data" : field.chart);
  if (!table) return [];
  const period = columnOf(table, "Period");
  const value = columnOf(table, typed ? "Value" : field.column);
  const unit = columnOf(table, typed ? "Unit" : "Reporting unit");
  const basis = columnOf(table, typed ? "Basis" : "Basis and limitation");
  const key = columnOf(table, "Field");
  if (period < 0 || value < 0 || unit < 0 || (typed && key < 0)) return [];
  return table.rows
    .filter(({ cells }) => !typed || cells[key]?.trim().toLowerCase() === field.field)
    .map(({ cells, line }) => ({
      period: cells[period] ?? "",
      written: cells[value] ?? "",
      unit: cells[unit] ?? "",
      basis: cells[basis] ?? "",
      line,
      tableLine: table.line,
    }));
}

function gaugePair(entry: OutputEntry, field: Field) {
  const typed = points(entry, field, true);
  const written = typed.length ? typed : points(entry, field, false);
  const found = latestReported(written, (point) => periodPlace(point.period));
  if (!found) return { written };
  const at = found.ordered.indexOf(found.latest);
  return { written, latest: found.latest, prior: found.ordered[at - 1] };
}

const gaugePoint = (entry: OutputEntry, field: Field) => gaugePair(entry, field).latest;

type Point = NonNullable<ReturnType<typeof gaugePoint>>;

/** The figure the tile draws, or null when it has none (a cell that is not a number, or not in the unit the figure is in). */
function gaugePlace(field: Field, latest: Point | undefined) {
  const ratio = (latest?.unit.trim() ?? "").toLowerCase() === "x";
  const reading = readFigure(latest?.written ?? "", ratio);
  const unitMatches = field.temperature ? ratio : Boolean(moneyCode(latest?.unit.trim() ?? ""));
  return { ratio, reading, place: reading.kind === "number" && unitMatches ? reading.text : null };
}

/** A written figure as read: a ratio may carry its "x". */
export const readFigure = (written: string, ratio: boolean) =>
  readCell(
    ratio && /^[-−]?[\d,.]+\s*x$/iu.test(written.trim())
      ? written.trim().replace(/\s*x$/iu, "")
      : written,
  );

const WRITTEN_END = /\s\/\s(\d{4})(-\d{2}-\d{2})\s*$/;

/**
 * The period as the change rule reads it. A written " / <end date>" is the only evidence two
 * periods are not a year apart (a changed year end), so the name alone stands for it only where
 * both ends are written exactly a year apart; otherwise the label stays whole and no change is drawn.
 */
function namedFor(point: { period: string }, other: { period: string }) {
  const [mine, theirs] = [WRITTEN_END.exec(point.period), WRITTEN_END.exec(other.period)];
  if (!mine && !theirs) return point.period;
  const apart =
    mine && theirs && mine[2] === theirs[2] && Math.abs(Number(mine[1]) - Number(theirs[1])) === 1;
  return apart ? writtenPeriodName(point.period) : point.period;
}

/**
 * The change: one year earlier (or the previous actual quarter) on the same written basis and unit, else none (missing is never
 * zero). The module page and Overview's strip both draw it; `key` is the surface's tone key.
 */
export function gaugeChange(latest: Point, prior: Point | undefined, key: string, ratio: boolean) {
  if (!prior || latest.basis.trim() !== prior.basis.trim()) return null;
  const [now, then] = [readFigure(latest.written, ratio), readFigure(prior.written, ratio)];
  if (now.kind !== "number" || then.kind !== "number") return null;
  const change = changeBetween(
    { period: namedFor(prior, latest), cell: then, unit: prior.unit },
    { period: namedFor(latest, prior), cell: now, unit: latest.unit },
  );
  if (change?.reading.kind !== "number" || change.sign === null) return null;
  const text = changeText(change.text, latest.unit, {
    priorPeriod: prior.period,
    currentPeriod: latest.period,
    priorValue: then.text,
  });
  if (text === null) return null;
  return { text, sign: change.sign, tone: tone(key, change.text, now.text, then.text) };
}

/** The same written net-leverage field used in Financial foundation's gauge. */
export const foundationNetPoint = (entry: OutputEntry) => gaugePoint(entry, NET);

/** Why a figure has no place: the reason as the module page's reader finds it. */
function noPlaceReason(
  entry: OutputEntry,
  field: Field,
  { written, latest }: ReturnType<typeof gaugePair>,
) {
  if (entry.output.parseError)
    return "The financial foundation's output could not be read; it is in Evidence.";
  if (!written.length) return "not in this run";
  if (!latest) return "The reported periods could not be ordered.";
  if (readFigure(latest.written, latest.unit.trim().toLowerCase() === "x").kind !== "number")
    return latest.written.trim() || "No value stated.";
  return `Written in ${latest.unit.trim() || "no unit"}, not ${field.temperature ? "x" : "a currency"}.`;
}

const BY_KEY = {
  gross: FIELDS[0],
  net: NET,
  cover: FIELDS[2],
  cash: FIELDS[3],
  undrawn: UNDRAWN,
} as const;

/**
 * One credit gauge figure as the module page reads it (typed Coverage data first, the chart table
 * second): the points of the source actually read, the figure it draws (null when none) and, when
 * none, the reason. Overview's strip reads through this same reader for the same period, while the
 * module page filters by its period chip (FY by default). On a handoff with several period kinds,
 * Overview shows the latest written figure of any kind and the module page shows the chosen kind's,
 * each tile naming its period.
 */
export function foundationGaugeReading(entry: OutputEntry, key: keyof typeof BY_KEY) {
  const field = BY_KEY[key];
  const pair = gaugePair(entry, field);
  const { place, ratio } = gaugePlace(field, pair.latest);
  return {
    ...pair,
    label: field.label,
    place,
    ratio,
    reason: place === null ? noPlaceReason(entry, field, pair) : undefined,
    line: pair.latest?.line ?? pair.written[0]?.tableLine,
  };
}

/**
 * The credit gauge figures (the module page's four and Overview's Undrawn facilities) that the
 * module's handoff gives no figure for, each with the reason and the handoff line it is written at.
 */
export function foundationGaugeGaps(entry: OutputEntry) {
  return (Object.keys(BY_KEY) as (keyof typeof BY_KEY)[]).flatMap((key) => {
    const { label, reason, line } = foundationGaugeReading(entry, key);
    return reason === undefined ? [] : [{ label, reason, line }];
  });
}

const badgeOf = (change: ReturnType<typeof gaugeChange>) => change && deltaBadgeProps(change);

/** How many of the card's four gauge figures have a place (`Total leverage`, `Net leverage`, `Interest cover`, `Cash`). */
export const foundationGaugeCount = (entry: OutputEntry) =>
  (["gross", "net", "cover", "cash"] as const).filter(
    (key) => foundationGaugeReading(entry, key).place !== null,
  ).length;

/**
 * True when at least one of the card's four figures has a place (item U, G-5). Undrawn facilities
 * is Overview's, not this card's, so it alone leaves the card empty and undrawn.
 */
export const foundationGaugeCollected = (entry: OutputEntry) => foundationGaugeCount(entry) > 0;

const GAUGE_COLUMNS = ["grid-cols-1", "grid-cols-1", "grid-cols-2", "grid-cols-3", "grid-cols-4"];

export function foundationGauges(lead: LeadProps) {
  const selected = FIELDS.map((field) => {
    const { latest, prior } = gaugePair(lead.entry, field);
    return { field, latest, prior, ...gaugePlace(field, latest) };
  });
  const count = selected.filter(({ place }) => place !== null).length;
  const columns = GAUGE_COLUMNS[count] ?? "grid-cols-1";
  const sectionLines = lead.entry.sections.flatMap((section) =>
    section.blocks.some((block) => selected.some(({ latest }) => latest?.tableLine === block.line))
      ? [section.line]
      : [],
  );
  return {
    sectionLines,
    content: (
      <div className={`grid ${columns} gap-(--bento-gap)`}>
        {selected.map(({ field, latest, prior, ratio, place }) => {
          const { label, temperature } = field;
          const href = evidencePath(lead.run.folder, lead.entry, latest?.line);
          return (
            <MetricTile
              key={label}
              label={label}
              value={place === null ? null : displayNumber(place, latest?.unit)}
              period={latest ? periodLabel(latest.period) : ""}
              basis={(latest && basisTag(latest.basis)) || null}
              delta={
                latest && place !== null
                  ? badgeOf(gaugeChange(latest, prior, field.change, ratio))
                  : null
              }
              temperature={
                temperature && ratio
                  ? temperatureMark(temperature, place, deskBands(lead.snapshot.creditBands))
                  : null
              }
              source={
                latest && (
                  <PublishedSource
                    href={href}
                    name={label}
                    context={{
                      heading: label,
                      statement: "",
                      details: [],
                      notes: {
                        recorded: [
                          { label: "Period", value: latest.period },
                          { label: "Written figure", value: latest.written },
                          { label: "Unit", value: latest.unit },
                        ].filter(({ value }) => value !== ""),
                        basis: latest.basis ? [latest.basis] : [],
                      },
                    }}
                  >
                    Source
                  </PublishedSource>
                )
              }
            />
          );
        })}
      </div>
    ),
    indicator: selected.some(({ latest }) => latest) ? undefined : ("gap" as const),
  };
}
