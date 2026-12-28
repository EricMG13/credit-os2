import { periodLabel } from "@/utils/periodLabel";
import type { Cell } from "../../overview/figureData";
import { LINE, niceAxis, SIZE, textWidth, wrap } from "../kit/marks";
import { group } from "../kit/numbers";

// The compact maturity wall drawn at its measured width (or wider with horizontal scroll when
// narrow), so its text is its real size (12 px ticks, years and amounts) at every width. A true
// year axis: one slot per year from the first to the last (a year with no row is a gap slot), then
// the undated buckets after an axis break. Dates/periods stay on the horizontal X-axis.

/** One period of the wall as `wallSlots` gives it: `cell` is null for a year with no row. */
export type WallSlot = { label: string; cell: Cell | null };

export type WallMark = {
  label: string;
  labelLines: string[];
  cell: Cell | null;
  undated: boolean;
  /** "bar": a stated amount; "gap": a stated gap; "none": a year with no row. */
  kind: "bar" | "gap" | "none";
  /** The amount as written, grouped; null for a gap. */
  text: string | null;
  x: number;
  y: number;
  width: number;
  height: number;
  /** Drawn at the 2 px minimum: a stated amount too small to see. */
  least: boolean;
  centre: number;
};

export type WallLayout = {
  layout: "columns";
  width: number;
  height: number;
  marks: WallMark[];
  /** Baseline y (at value 0). */
  base: number;
  /** First baseline y for wrapped X-axis period labels. */
  labelTop: number;
  /** Where the axis break glyph is drawn (x), or null with no undated bucket. */
  breakAt: number | null;
  ticks: { value: number; label: string; at: number }[];
  from: number;
  to: number;
};

const THINNEST = 2;
const GAP_MARK = 22;
const BREAK = 26;
const PLOT = 116;
const TOP = 22;
const RIGHT_PAD = 10;
const MAX_SLOT_WRAP = 52;
/** The two words a gap column writes above its slot. */
export const GAP_WORDS = { gap: ["Not", "supplied"], none: ["No", "row"] } as const;

const valueOf = (slot: WallSlot) => slot.cell?.value ?? null;
const kindOf = (slot: WallSlot): WallMark["kind"] =>
  slot.cell === null ? "none" : slot.cell.value === null ? "gap" : "bar";
const textOf = (slot: WallSlot) =>
  slot.cell && slot.cell.value !== null ? group(slot.cell.text) : null;

function nonLabelNeed(slot: WallSlot) {
  const kind = kindOf(slot);
  const words = kind === "bar" ? [] : GAP_WORDS[kind];
  return Math.max(
    textWidth(textOf(slot) ?? "", SIZE.value),
    ...words.map((word) => textWidth(word, SIZE.tick)),
  );
}

function rawNeed(slot: WallSlot) {
  const baseNeed = nonLabelNeed(slot);
  const lines = wrap(slot.label, Math.max(MAX_SLOT_WRAP, baseNeed), SIZE.tick);
  const labelNeed = Math.max(...lines.map((line) => textWidth(line, SIZE.tick)));
  return Math.max(baseNeed, labelNeed);
}

/** Minimum horizontal slot width a column needs after wrapping long period labels. */
function columnNeed(slot: WallSlot) {
  return rawNeed(slot) + 6;
}

/** Room needed by dated slots: sum of individual needs, floored by any neighbouring pair's clear pitch. */
function datedRoomNeed(dated: readonly WallSlot[]) {
  if (dated.length === 0) return 0;
  const raw = dated.map(rawNeed);
  const sum = raw.reduce((total, width) => total + width + 6, 0);
  let maxPitch = Math.max(raw[0] ?? 0, raw.at(-1) ?? 0);
  for (let i = 1; i < raw.length; i += 1) {
    maxPitch = Math.max(maxPitch, ((raw[i - 1] ?? 0) + (raw[i] ?? 0)) / 2 + 4);
  }
  return Math.max(sum, dated.length * maxPitch);
}

/** The wall at `width` px: always columns on the X-axis, expanding `width` when slots need room. */
export function wallLayout(dated: WallSlot[], undated: WallSlot[], width: number): WallLayout {
  const values = [...dated, ...undated].flatMap((slot) => valueOf(slot) ?? []);
  const axis = niceAxis(values, { zero: true });
  const gutter = Math.max(0, ...axis.ticks.map((tick) => textWidth(tick.label, SIZE.tick))) + 10;
  const split = dated.length > 0 && undated.length > 0;
  const datedRoom = datedRoomNeed(dated);
  const needUndated = Math.max(0, ...undated.map(columnNeed));
  const minRoom = datedRoom + undated.length * needUndated;
  const layoutWidth = Math.max(
    width,
    Math.ceil(gutter + RIGHT_PAD + (split ? BREAK : 0) + minRoom),
  );
  const room = layoutWidth - gutter - RIGHT_PAD - (split ? BREAK : 0);
  const even = room / Math.max(1, dated.length + undated.length);
  const maxUndated = undated.length ? (room - datedRoom) / undated.length : 0;
  const undatedSlot = undated.length ? Math.min(maxUndated, Math.max(even, needUndated)) : 0;
  const datedSlot = dated.length ? (room - undated.length * undatedSlot) / dated.length : 0;
  const maxGapLines = Math.max(
    0,
    ...[...dated, ...undated].map((slot) => {
      const kind = kindOf(slot);
      return kind === "bar" ? 0 : GAP_WORDS[kind].length;
    }),
  );
  const minAboveZero = maxGapLines > 0 ? GAP_MARK + 5 + (maxGapLines - 1) * 13 + 10 : 0;
  const zeroRatio = axis.end / Math.max(1e-9, axis.end - axis.start);
  const plotTop = minAboveZero > 0 && zeroRatio <= 0 ? TOP + minAboveZero : TOP;
  const plotHeight =
    minAboveZero > 0 && zeroRatio > 0 ? Math.max(PLOT, Math.ceil(minAboveZero / zeroRatio)) : PLOT;
  const plotBottom = plotTop + plotHeight;
  const y = (value: number) => axis.place(value, plotBottom, plotTop);
  const zero = y(0);
  const minSlot =
    dated.length && undated.length
      ? Math.min(datedSlot, undatedSlot)
      : dated.length
        ? datedSlot
        : undatedSlot;
  const bar = Math.min(40, minSlot * 0.62);
  const hasNegative = values.some((value) => value < 0);
  const labelTop = plotBottom + (hasNegative ? 30 : 18);
  const marks = [...dated, ...undated].map((slot, at): WallMark => {
    const isUndated = at >= dated.length;
    const slotWidth = isUndated ? undatedSlot : datedSlot;
    const start = isUndated
      ? gutter + dated.length * datedSlot + (split ? BREAK : 0) + (at - dated.length) * undatedSlot
      : gutter + at * datedSlot;
    const centre = start + slotWidth / 2;
    const kind = kindOf(slot);
    const value = valueOf(slot);
    const span = value === null ? GAP_MARK : Math.abs(y(value) - zero);
    const least = value !== null && value !== 0 && span < THINNEST;
    const height = value === 0 ? 0 : Math.max(THINNEST, span);
    return {
      label: slot.label,
      labelLines: wrap(periodLabel(slot.label), Math.max(1, slotWidth - 8), SIZE.tick),
      cell: slot.cell,
      undated: isUndated,
      kind,
      text: textOf(slot),
      x: centre - bar / 2,
      y: value !== null && value < 0 ? zero : zero - height,
      width: bar,
      height,
      least,
      centre,
    };
  });
  const last = marks.at(-1);
  const lastLineHalf = last
    ? Math.max(...last.labelLines.map((line) => textWidth(line, SIZE.tick))) / 2
    : 0;
  const finalWidth = last
    ? Math.max(layoutWidth, Math.ceil(last.centre + lastLineHalf + 8))
    : layoutWidth;
  const maxLines = Math.max(1, ...marks.map((mark) => mark.labelLines.length));
  return {
    layout: "columns",
    width: finalWidth,
    height: labelTop + (maxLines - 1) * LINE + 8,
    marks,
    base: zero,
    labelTop,
    breakAt: split ? gutter + dated.length * datedSlot + BREAK / 2 : null,
    ticks: axis.ticks.map((tick) => ({ value: tick.value, label: tick.label, at: y(tick.value) })),
    from: gutter,
    to: finalWidth - RIGHT_PAD,
  };
}
