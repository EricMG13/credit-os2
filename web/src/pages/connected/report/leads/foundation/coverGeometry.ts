import { periodLabel } from "@/utils/periodLabel";
import type { DeltaBadgeProps } from "@/components/kit/DeltaBadge";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import type { TableViewData } from "../kit/LeadFrame";
import { gapSlotHeight, LINE, niceAxis, signedText, SIZE, textWidth, wrap } from "../kit/marks";
import type { LegendEntry } from "../kit/marks/Legend";
import { group } from "../kit/numbers";
import { isReported, unplacedNotes } from "../kit/tables";
import { cellText, handoffWords, type InterestCover } from "./foundationData";

// Interest cover as a vertical plot with periods chronologically along the horizontal X-axis and
// cover multiple along the vertical Y-axis from zero: the latest reported period as the dot and
// the others as rings, consecutive stated periods joined (a line by period). A stated gap is a
// hatched slot in its period column with its reason; words are written in place. A period the
// period order cannot place is drawn last, not joined, and named in a note. The one change
// printed is the kit's (`changeBetween`), between the two latest reported periods, with its
// better/worse from signal.ts.

/** A figure as the reader sees it: the stated number grouped, with the table's unit. */
function coverText(text: string, unit: string) {
  const grouped = group(text);
  return /^[x%]$/i.test(unit) ? `${grouped}${unit}` : `${grouped} ${unit}`;
}

type Mark =
  | { kind: "value"; value: number; text: string }
  | { kind: "gap"; reason: string }
  | { kind: "words"; text: string };

type CoverColumn = {
  label: string;
  labelLines: string[];
  mark: Mark;
  /** True for the latest stated number: drawn as the dot. */
  latest: boolean;
  /** X centre of the column. */
  x: number;
  /** Width of the column's gap slot (gap columns only). */
  gapWidth: number;
  /** Height of the column's gap slot (gap columns only). */
  gapHeight: number;
  /** Wrapped words in the column (words columns only). */
  lines: string[];
};

export type CoverLayout = {
  layout: "columns";
  width: number;
  height: number;
  plotTop: number;
  plotBottom: number;
  from: number;
  to: number;
  /** Y coordinate of the 0 baseline. */
  base: number;
  /** First baseline Y for wrapped X-axis period labels. */
  labelTop: number;
  columns: CoverColumn[];
  ticks: { value: number; label: string; at: number }[];
  y: (value: number) => number;
  /** Segments between consecutive columns that both state a number: the line by period. */
  links: { from: [number, number]; to: [number, number] }[];
};

const PLOT_TOP = 24;
const PLOT_HEIGHT = 120;
const RIGHT_PAD = 8;
const MIN_COL = 56;
const MAX_SLOT_WRAP = 104;
const GAP_MIN_HEIGHT = 36;
const GAP_MAX_WIDTH = 156;

function markOf(cover: InterestCover, at: number): Mark {
  const cell = cover.values[at]?.cell;
  if (!cell) return { kind: "words", text: "" };
  if (cell.kind === "number")
    return { kind: "value", value: cell.value, text: coverText(cell.text, cover.unit) };
  if (cell.kind === "gap") return { kind: "gap", reason: cellText(cell) };
  return { kind: "words", text: handoffWords(cell.text) };
}

const marksOf = (cover: InterestCover) => cover.values.map((_, at) => markOf(cover, at));

/**
 * The row of the latest reported period that states a number, or -1: the one drawn as the dot.
 * A pro forma or forecast period is never the latest (kit `isReported`).
 */
const latestStated = (cover: InterestCover, marks: readonly Mark[]) =>
  cover.values
    .map((value, at) => marks[at]?.kind === "value" && isReported(value.label))
    .lastIndexOf(true);

/** The legend: the other periods' ring, the latest reported period's dot, the gap's hatch where drawn. */
export function coverLegend(cover: InterestCover): LegendEntry[] {
  const marks = marksOf(cover);
  const latest = cover.values[latestStated(cover, marks)];
  const others = cover.values
    .filter((value, at) => marks[at]?.kind === "value" && value !== latest)
    .map((value) => periodLabel(value.label));
  return [
    ...(others.length
      ? [{ kind: "ring" as const, tone: "prior" as const, text: others.join(", ") }]
      : []),
    ...(latest && others.length ? [{ kind: "dot" as const, text: periodLabel(latest.label) }] : []),
    ...(marks.some((mark) => mark.kind === "gap")
      ? [{ kind: "hatch" as const, text: "Not stated" }]
      : []),
  ];
}

/** Minimum horizontal slot width a period column needs so labels, values and gaps never collide. */
function columnNeed(label: string, mark: Mark) {
  const valueNeed = mark.kind === "value" ? textWidth(mark.text, SIZE.value) : 0;
  const bodyNeed =
    mark.kind === "gap"
      ? Math.max(88, Math.min(GAP_MAX_WIDTH, textWidth(mark.reason, SIZE.label) + 24))
      : mark.kind === "words"
        ? Math.min(140, Math.max(MIN_COL - 12, textWidth(mark.text, SIZE.label)))
        : 0;
  const labelLines = wrap(label, Math.max(MAX_SLOT_WRAP, valueNeed, bodyNeed), SIZE.label);
  const labelNeed = Math.max(...labelLines.map((line) => textWidth(line, SIZE.label)));
  return Math.max(MIN_COL, valueNeed + 12, bodyNeed + 12, labelNeed + 12);
}

/** Where every column, mark and tick sits at `width` px (expanding `width` for X-scroll if needed). */
export function coverLayout(cover: InterestCover, width: number): CoverLayout {
  const marks = marksOf(cover);
  const lastValue = latestStated(cover, marks);
  const entries = cover.values.map((value, at) => ({
    label: value.label,
    mark: marks[at] ?? { kind: "words" as const, text: "" },
    latest: at === lastValue,
  }));
  const values = marks.flatMap((mark) => (mark.kind === "value" ? [mark.value] : []));
  const axis = niceAxis([0, ...values], { zero: true, suffix: /^x$/i.test(cover.unit) ? "x" : "" });
  const from = Math.max(24, ...axis.ticks.map((tick) => textWidth(tick.label, SIZE.tick))) + 12;
  const count = Math.max(1, entries.length);
  const need = Math.max(
    MIN_COL,
    ...entries.map((entry) => columnNeed(periodLabel(entry.label), entry.mark)),
  );
  const layoutWidth = Math.max(width, Math.ceil(from + count * need + RIGHT_PAD));
  const to = layoutWidth - RIGHT_PAD;
  const colWidth = (to - from) / count;
  const content = entries.map(({ mark }) => {
    if (mark.kind === "gap") {
      const gapWidth = Math.min(GAP_MAX_WIDTH, Math.max(40, colWidth - 8));
      const gapHeight = gapSlotHeight(gapWidth, GAP_MIN_HEIGHT, mark.reason);
      return { lines: [] as string[], gapWidth, gapHeight, aboveZero: gapHeight + 6 };
    }
    if (mark.kind === "words") {
      const lines = wrap(mark.text, Math.max(40, colWidth - 8), SIZE.label);
      return { lines, gapWidth: 0, gapHeight: 0, aboveZero: lines.length * LINE + 8 };
    }
    return { lines: [] as string[], gapWidth: 0, gapHeight: 0, aboveZero: 0 };
  });
  const minAboveZero = Math.max(0, ...content.map((item) => item.aboveZero));
  const zeroRatio = axis.end / Math.max(1e-9, axis.end - axis.start);
  const plotTop = minAboveZero > 0 && zeroRatio <= 0 ? PLOT_TOP + minAboveZero : PLOT_TOP;
  const plotHeight =
    minAboveZero > 0 && zeroRatio > 0
      ? Math.max(PLOT_HEIGHT, Math.ceil(minAboveZero / zeroRatio))
      : PLOT_HEIGHT;
  const plotBottom = plotTop + plotHeight;
  const y = (value: number) => axis.place(value, plotBottom, plotTop);
  const base = y(0);
  const hasNegative = axis.start < 0 || values.some((value) => value < 0);
  const labelTop = plotBottom + (hasNegative ? 32 : 22);
  const columns: CoverColumn[] = entries.map((entry, at) => {
    const item = content[at] ?? { lines: [], gapWidth: 0, gapHeight: 0 };
    return {
      ...entry,
      labelLines: wrap(periodLabel(entry.label), Math.max(40, colWidth - 10), SIZE.label),
      x: from + (at + 0.5) * colWidth,
      gapWidth: item.gapWidth,
      gapHeight: item.gapHeight,
      lines: item.lines,
    };
  });
  // A period the period order could not place is drawn last and never joined.
  const placed = (label: string) => !cover.unplaced.includes(label);
  const links = columns.slice(1).flatMap((col, at) => {
    const before = columns[at];
    if (before?.mark.kind !== "value" || col.mark.kind !== "value") return [];
    if (!placed(before.label) || !placed(col.label)) return [];
    if (cover.separations.some(({ from: a, to: b }) => a === before.label && b === col.label))
      return [];
    const fromPt: [number, number] = [before.x, y(before.mark.value)];
    return [{ from: fromPt, to: [col.x, y(col.mark.value)] as [number, number] }];
  });
  const maxLabelLines = Math.max(1, ...columns.map((col) => col.labelLines.length));
  return {
    layout: "columns",
    width: layoutWidth,
    height: labelTop + (maxLabelLines - 1) * LINE + 8,
    plotTop,
    plotBottom,
    from,
    to,
    base,
    labelTop,
    columns,
    ticks: axis.ticks.map((tick) => ({ value: tick.value, label: tick.label, at: y(tick.value) })),
    y,
    links,
  };
}

/** The one change as the kit gives it: the periods compared, and the badge's props (null where the written change has no readable direction). */
export type CoverChange = { period: string; text: string; badge: DeltaBadgeProps | null };

/**
 * The one change, or null: "FY2023 to FY2024" and the change exactly as the kit gives it, drawn by
 * `DeltaBadge`; its better/worse tone only from signal.ts. No direction words in the text (G-7).
 */
export function coverChange(cover: InterestCover): CoverChange | null {
  const { change, comparison } = cover;
  if (!change || !comparison) return null;
  const value = change.reading.kind === "number" ? change.reading.value : 0;
  const text = change.stated
    ? change.text
    : coverText(signedText(group(change.text), value), cover.unit);
  return {
    period: `${periodLabel(comparison.from)} to ${periodLabel(comparison.to)}`,
    text,
    badge:
      change.sign === null ? null : deltaBadgeProps({ text, sign: change.sign, tone: cover.tone }),
  };
}

/** The notes under the strip: the periods the period order could not place, then the module's own. */
export const coverNotes = (cover: InterestCover) => [
  ...unplacedNotes(cover.unplaced, cover.values.length),
  ...cover.notes,
];

/** The figure's reading: every period with its figure as written, gaps with their reasons. */
export function coverReading(cover: InterestCover) {
  const parts = marksOf(cover).map((mark, at) => {
    const label = periodLabel(cover.values[at]?.label ?? "");
    if (mark.kind === "value") return `${label} ${mark.text}`;
    if (mark.kind === "gap") return `${label} not stated: ${mark.reason}`;
    return `${label} ${mark.text}`;
  });
  const change = coverChange(cover);
  const changeWords = change && `${change.period}: ${change.badge?.label ?? change.text}`;
  const order = cover.ordered ? "by period" : "by period, those not placed in time order last";
  return `${cover.label}, ${cover.unit}, ${order}: ${parts.join(", ")}.${changeWords ? ` ${changeWords}.` : ""} Axis from 0.`;
}

/** The table view: each period, its figure as written, and the module's basis words. */
export function coverTable(cover: InterestCover): TableViewData {
  return {
    caption: `${cover.label}, ${cover.unit}`,
    headers: ["Period", `${cover.label}, ${cover.unit}`, "Basis and limitation"],
    rows: cover.values.map((value, at) => [
      periodLabel(value.label),
      value.cell
        ? value.cell.kind === "number"
          ? group(value.cell.text)
          : cellText(value.cell)
        : "",
      cover.bases[at] ?? "",
    ]),
  };
}
