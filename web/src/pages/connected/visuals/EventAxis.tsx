import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { cx } from "@/utils/cx";
import { periodLabel } from "@/utils/periodLabel";
import {
  endOf,
  eventDateLabel,
  EVENT_LANES,
  isPeriod,
  Legend,
  Mark,
  recordedRange,
  SPAN_STYLE,
  type EventRecord,
} from "./EventLane";

const DAY = 86_400_000;
/** The plot's default least width; a narrower container scrolls sideways inside its frame (F5e). */
const DEFAULT_MIN_PLOT_PX = 720;
/** The plot's width before it is measured. */
const FALLBACK_PX = 560;
/** One row of labelled marks; a target is at most this tall (44px on a phone). */
const ROW_PX = 48;
/** Half the widest hit area, so neighbouring targets never overlap. */
const HALF_HIT_PX = 22;
const LABEL_GAP_PX = 6;
/** Minimum gap between adjacent axis tick labels so year/month marks never crowd. */
const TICK_LABEL_GAP_PX = 12;
/** A label may reach this far past the plot into its margin. */
const BOUND_PX = 12;
/** Space kept between the as-of rule and any label text, and inside a bar before its label. */
const RULE_CLEAR_PX = 6;
const INSIDE_PAD_PX = 6;
/** The least width worth drawing a truncated label in. */
const MIN_LABEL_PX = 56;
/** The widths a crowded lane's names are cut to, widest first; a cut is kept only if it saves a row. */
const NARROW_PX = [200, 152, 120];
const NARROW_COMPACT_PX = [180, 140];
/** A lane taking more rows than this draws shorter labels. */
const ROW_CAP = 3;
const HISTORICAL_ROW_CAP = 6;
/** A period bar this wide can carry its own label. */
const INSIDE_MIN_PX = 72;
const TICK_GAP_PX = 72;
const PAD_DAYS = 30;
/** Padding a tick label carries left of its text (pl-1), plus a pixel of slack. */
const TICK_PAD_PX = 5;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** Under about two years the axis is ticked by month, otherwise by year. */
const MONTH_TICK_RANGE = 2 * 366 * DAY;
const YEAR_MS = 365.25 * DAY;
const OUTLIER_MIN_SPAN = 40 * YEAR_MS;
const OUTLIER_MIN_GAP = 25 * YEAR_MS;
const MAX_OUTLIER_PREFIX = 3;
const EARLIER_COL_PX = 144;

type Category = EventRecord["category"];

/** `below`: a period's label drawn whole on its own row under the bar, right-aligned to its end. */
type Side = "right" | "left" | "inside" | "below";

type Placed = {
  event: EventRecord;
  /** Left edge, percent of the plot. */
  start: number;
  /** A period's recorded width, percent of the plot; 0 for a day. */
  width: number;
  row: number;
  side: Side;
  /** The most pixels the label may take; the text decides the rest. */
  labelPx: number;
  /** An inside label starts this far right of its default so it clears the as-of rule. */
  shift: number;
  /** A below label that must cross the as-of rule: it drops its background so the rule shows. */
  crossed: boolean;
};

/** Text widths: measured on a canvas in the page's own fonts, estimated where there is no canvas. */
type Kind = "mono" | "name" | "tick";
type Measure = (text: string, kind: Kind) => number;

const ESTIMATE: Measure = (text, kind) => text.length * (kind === "mono" ? 7.4 : 7.2);

/** A 2d canvas for measuring text, or null where there is none (jsdom reports one as an error). */
function measuringContext() {
  if (typeof navigator !== "undefined" && /jsdom/i.test(navigator.userAgent)) return null;
  try {
    return document.createElement("canvas").getContext("2d");
  } catch {
    return null;
  }
}

const fontOf = (element: Element | null) => {
  if (!element) return "";
  const { fontStyle, fontWeight, fontSize, fontFamily } = getComputedStyle(element);
  return fontSize && fontFamily ? `${fontStyle} ${fontWeight} ${fontSize} ${fontFamily}` : "";
};

type Fonts = Record<Kind, string>;

/** A measuring function for the label fonts; it re-reads them when the page's fonts finish loading. */
function useTextWidth() {
  const mono = useRef<HTMLSpanElement>(null);
  const name = useRef<HTMLSpanElement>(null);
  const tick = useRef<HTMLSpanElement>(null);
  const canvas = useRef<CanvasRenderingContext2D | null>(null);
  const [fonts, setFonts] = useState<Fonts | null>(null);
  useEffect(() => {
    canvas.current = measuringContext();
    if (!canvas.current) return;
    const read = () => {
      setFonts({
        mono: fontOf(mono.current),
        name: fontOf(name.current),
        tick: fontOf(tick.current),
      });
    };
    read();
    void (document as Partial<Document>).fonts?.ready.then(read);
  }, []);
  const measure: Measure = (text, kind) => {
    const font = fonts?.[kind];
    const context = canvas.current;
    if (!context || !font) return ESTIMATE(text, kind);
    context.font = font;
    return context.measureText(text).width;
  };
  const probes = (
    <>
      <span
        ref={mono}
        aria-hidden="true"
        className="invisible absolute font-mono text-caption tabular-nums"
      />
      <span ref={name} aria-hidden="true" className="invisible absolute text-small font-medium" />
      <span
        ref={tick}
        aria-hidden="true"
        className="invisible absolute text-caption tabular-nums"
      />
    </>
  );
  return { measure, probes };
}

/** What a label takes: the date in mono, a gap, then the name (cut to `cap` when a lane is crowded). */
const labelWidth = (event: EventRecord, measure: Measure, cap: number) =>
  Math.ceil(
    measure(eventDateLabel(event.date), "mono") + 6 + Math.min(measure(event.event, "name"), cap),
  ) + 2;

type Extent = { left: number; right: number };

type Frame = { startPx: number; widthPx: number; period: boolean; minReadable: number };

function extentOf({ startPx, widthPx, period }: Frame, side: Side, label: number): Extent {
  const left = period ? startPx : startPx - HALF_HIT_PX;
  const right = period ? startPx + Math.max(widthPx, 2 * HALF_HIT_PX) : startPx + HALF_HIT_PX;
  if (side === "inside" || side === "below") return { left, right };
  return side === "left"
    ? { left: left - LABEL_GAP_PX - label, right }
    : { left, right: right + LABEL_GAP_PX + label };
}

const overlaps = (a: Extent, b: Extent) =>
  a.left < b.right + LABEL_GAP_PX && b.left < a.right + LABEL_GAP_PX;

/** A side, the width its label takes in the packing, and the most it may use before it truncates. */
type Choice = { side: Side; label: number; max: number; shift: number; crossed?: boolean };

/** Whether the as-of rule (a plot x, or null) would strike text drawn between `left` and `right`. */
const struck = (rule: number | null, left: number, right: number) =>
  rule !== null && rule > left - RULE_CLEAR_PX && rule < right + RULE_CLEAR_PX;

/**
 * A label drawn inside a period's bar: the whole bar, or, where the as-of rule crosses the bar,
 * the side of the rule that holds the label (the label is nudged; the rule stays put).
 */
function insideChoice(frame: Frame, wanted: number, rule: number | null): Choice | null {
  const whole = Math.floor(frame.widthPx - 10);
  const at = rule === null ? -1 : rule - frame.startPx;
  if (at <= 0 || at >= frame.widthPx) return { side: "inside", label: whole, max: whole, shift: 0 };
  const before = Math.floor(at - RULE_CLEAR_PX - INSIDE_PAD_PX);
  const after = Math.floor(frame.widthPx - at - RULE_CLEAR_PX - 4);
  const best = [before, after].find((room) => room >= wanted) ?? Math.max(before, after);
  if (best < MIN_LABEL_PX) return null;
  const shift = best === before ? 0 : Math.ceil(at + RULE_CLEAR_PX - INSIDE_PAD_PX);
  return { side: "inside", label: best, max: best, shift };
}

/**
 * A label under its bar, ending at the bar's end and kept inside the plot; `shift` is its left
 * offset. Where the as-of rule would cross it, it moves to the side of the rule that holds the
 * bar's end (else the other side), whole and inside the plot. If neither side holds it whole, it
 * keeps its place at the bar's end: a label is never cut.
 */
function belowChoice(frame: Frame, wanted: number, plotPx: number, rule: number | null): Choice {
  const label = Math.min(wanted, plotPx);
  const end = frame.startPx + frame.widthPx;
  const rawHome = frame.period ? end - label : frame.startPx - label / 2;
  const home = Math.max(0, Math.min(plotPx - label, rawHome));
  const clear = rule === null || !struck(rule, home, home + label);
  const after = rule === null ? home : Math.ceil(rule + RULE_CLEAR_PX);
  const before = rule === null ? home : Math.floor(rule - RULE_CLEAR_PX) - label;
  const anchor = frame.period ? end : frame.startPx;
  const goRight = rule !== null && (frame.period ? anchor >= rule : anchor > rule);
  if (!frame.period && !clear) {
    const own: [number, number] = goRight ? [plotPx - after, after] : [before + label, 0];
    const other: [number, number] = goRight ? [before + label, 0] : [plotPx - after, after];
    const [room, edge] = own[0] >= MIN_LABEL_PX ? own : other;
    const size = Math.min(label, room);
    const shift = Math.max(edge, Math.min(edge + room - size, home)) - frame.startPx;
    if (room >= MIN_LABEL_PX) return { side: "below", label: size, max: size, shift };
  }
  const sides = goRight ? [after, before] : [before, after];
  const moved = sides.find((at) => at >= 0 && at + label <= plotPx);
  const left = clear ? home : (moved ?? home);
  const crossed = !clear && moved === undefined;
  const shift = frame.period ? Math.round(left - frame.startPx) : left - frame.startPx;
  return { side: "below", label, max: label, shift, crossed };
}

function clearSideRoom(
  hit: Extent,
  side: "right" | "left",
  room: number,
  rule: number | null,
): number {
  if (rule === null) return room;
  if (side === "right" && hit.right < rule) {
    return Math.min(room, Math.floor(rule - RULE_CLEAR_PX - hit.right - LABEL_GAP_PX));
  }
  if (side === "left" && hit.left > rule) {
    return Math.min(room, Math.floor(hit.left - LABEL_GAP_PX - (rule + RULE_CLEAR_PX)));
  }
  return room;
}

/** The sides a label can take, best first, each with the room it has inside the plot. */
function choices(frame: Frame, wanted: number, plotPx: number, rule: number | null): Choice[] {
  const hit = extentOf(frame, "inside", 0);
  const sides = [
    { side: "right" as const, room: Math.floor(plotPx + BOUND_PX - hit.right - LABEL_GAP_PX) },
    { side: "left" as const, room: Math.floor(hit.left - LABEL_GAP_PX + BOUND_PX) },
  ];
  const roomy = frame.period && frame.widthPx >= INSIDE_MIN_PX;
  const within = roomy ? insideChoice(frame, wanted, rule) : null;
  if (within && within.label >= wanted) return [within];
  const fits = sides.filter(({ room }) => room >= wanted);
  const clear = fits.filter(({ side }) => {
    const { left, right } = extentOf(frame, side, wanted);
    return side === "left" ? !struck(rule, left, hit.left) : !struck(rule, hit.right, right);
  });
  const whole = clear.map(({ side, room }) => ({
    side,
    label: wanted,
    max: room,
    shift: 0,
  }));
  if (whole.length) return whole;
  if (frame.period) return [belowChoice(frame, wanted, plotPx, rule)];
  const sideChoices = sides.map((entry) => ({
    ...entry,
    clear: clearSideRoom(hit, entry.side, entry.room, rule),
  }));
  const [bestClear] = [...sideChoices].sort((a, b) => b.clear - a.clear);
  const [bestRaw] = [...sideChoices].sort((a, b) => b.room - a.room);
  const below = belowChoice(frame, wanted, plotPx, rule);
  const clearWidth = bestClear ? Math.min(wanted, bestClear.clear) : 0;
  if (
    !below.crossed &&
    below.label >= MIN_LABEL_PX &&
    (below.label >= wanted ||
      (below.label > clearWidth + 24 && clearWidth < Math.min(wanted, frame.minReadable)))
  ) {
    return [below];
  }
  if (bestClear && bestClear.clear >= MIN_LABEL_PX) {
    const cap = Math.min(wanted, bestClear.clear);
    return [{ side: bestClear.side, label: cap, max: cap, shift: 0 }];
  }
  if (!below.crossed && below.label >= MIN_LABEL_PX) return [below];
  if (bestRaw && bestRaw.room >= MIN_LABEL_PX) {
    const cap = Math.min(wanted, bestRaw.room);
    return [
      {
        side: bestRaw.side,
        label: cap,
        max: cap,
        shift: 0,
        crossed: bestRaw.room > bestRaw.clear,
      },
    ];
  }
  const side = bestRaw?.side ?? "right";
  return [
    {
      side,
      label: MIN_LABEL_PX,
      max: MIN_LABEL_PX,
      shift: 0,
      crossed: rule !== null && clearSideRoom(hit, side, MIN_LABEL_PX, rule) < MIN_LABEL_PX,
    },
  ];
}

/** `extra` is the label's extent on the row under the bar, for a `below` label. */
type Option = Choice & { extent: Extent; extra?: Extent };

/** A placed label with the geometry the packing used. */
type Slotted = { extent: Extent; frame: Frame; item: Placed };

/** The first row, from the top, where one of the options overlaps nothing. */
function slot(rows: Slotted[][], options: Option[]) {
  for (let row = 0; ; row += 1) {
    const option = options.find(
      (candidate) =>
        (rows[row] ?? []).every((other) => !overlaps(candidate.extent, other.extent)) &&
        (!candidate.extra ||
          (rows[row + 1] ?? []).every(
            (other) => !overlaps(candidate.extra as Extent, other.extent),
          )),
    );
    if (option) return { row, option };
  }
}

/** Fits each side label inside the gap before its same-row neighbour or as-of rule (expanding only cut labels). */
function fitRowLabels(rows: Slotted[][], plotPx: number, rule: number | null, expand: boolean) {
  for (const row of rows) {
    for (const entry of row) {
      const { item, frame, extent } = entry;
      if (item.side === "inside" || item.side === "below") continue;
      const hit = extentOf(frame, "inside", 0);
      const rest = row.filter((other) => other !== entry);
      if (item.side === "right") {
        const next = rest.filter((o) => o.extent.left >= hit.right).map((o) => o.extent.left);
        const boundedByRule = !item.crossed && rule !== null && hit.right < rule;
        const ruleEdge = boundedByRule ? rule - RULE_CLEAR_PX : Infinity;
        const edge = Math.min(
          plotPx + BOUND_PX + LABEL_GAP_PX,
          ruleEdge,
          ...next.map((n) => n - LABEL_GAP_PX),
        );
        const room = Math.max(0, Math.floor(edge - hit.right - LABEL_GAP_PX));
        if (!expand) {
          item.labelPx = Math.min(item.labelPx, room);
        } else {
          item.labelPx = boundedByRule ? room : Math.max(item.labelPx, room);
          extent.right = hit.right + LABEL_GAP_PX + item.labelPx;
        }
      } else {
        const prev = rest.filter((o) => o.extent.right <= hit.left).map((o) => o.extent.right);
        const boundedByRule = !item.crossed && rule !== null && hit.left > rule;
        const ruleEdge = boundedByRule ? rule + RULE_CLEAR_PX : -Infinity;
        const edge = Math.max(-BOUND_PX, ruleEdge, ...prev.map((p) => p + LABEL_GAP_PX));
        const room = Math.max(0, Math.floor(hit.left - LABEL_GAP_PX - edge));
        if (!expand) {
          item.labelPx = Math.min(item.labelPx, room);
        } else {
          item.labelPx = boundedByRule ? room : Math.max(item.labelPx, room);
          extent.left = hit.left - LABEL_GAP_PX - item.labelPx;
        }
      }
    }
  }
}

/** Stack labelled marks into sub-rows so no label or hit area covers another. */
function stack(
  events: EventRecord[],
  min: number,
  range: number,
  plotPx: number,
  measure: Measure,
  cap: number,
  rule: number | null,
): Placed[] {
  const pct = (time: number) => (time - min) / range;
  const rows: Slotted[][] = [];
  const placed = [...events]
    .sort((a, b) => a.from - b.from || a.to - b.to || a.index - b.index)
    .map((event) => {
      const start = pct(event.from) * 100;
      const width = isPeriod(event) ? (pct(endOf(event)) - pct(event.from)) * 100 : 0;
      const frame = {
        startPx: (start / 100) * plotPx,
        widthPx: (width / 100) * plotPx,
        period: isPeriod(event),
        minReadable: Math.max(MIN_LABEL_PX, labelWidth(event, measure, 72)),
      };
      const wanted = labelWidth(event, measure, cap);
      const options = choices(frame, wanted, plotPx, rule).map((choice) => ({
        ...choice,
        max:
          choice.side === "inside" || choice.side === "below" || !Number.isFinite(cap)
            ? choice.max
            : Math.min(choice.max, wanted),
        extent: extentOf(frame, choice.side, choice.label),
        extra:
          choice.side === "below"
            ? {
                left: frame.startPx + choice.shift,
                right: frame.startPx + choice.shift + choice.label,
              }
            : undefined,
      }));
      const { row, option } = slot(rows, options);
      const item: Placed = {
        event,
        start,
        width,
        row,
        side: option.side,
        labelPx: option.max,
        shift: option.shift,
        crossed: option.crossed === true,
      };
      (rows[row] ??= []).push({ extent: option.extent, frame, item });
      if (option.extra) (rows[row + 1] ??= []).push({ extent: option.extra, frame, item });
      return item;
    });
  fitRowLabels(rows, plotPx, rule, Number.isFinite(cap));
  return placed;
}

/** Rows an item takes: its own, and the one under it for a `below` label. */
const rowsOf = ({ row, side }: Placed) => row + (side === "below" ? 2 : 1);

const rowCount = (placed: Placed[]) => Math.max(0, ...placed.map(rowsOf));

/**
 * Pack a lane with whole labels. When that takes more than a few rows, narrow the names step by
 * step, keeping a narrower step only if it lowers the row count. A label always keeps its date.
 */
function place(
  events: EventRecord[],
  min: number,
  range: number,
  plotPx: number,
  measure: Measure,
  rule: number | null,
): Placed[] {
  const pack = (cap: number) => stack(events, min, range, plotPx, measure, cap, rule);
  let best = pack(Infinity);
  const compact = plotPx < 700;
  const rowCap = compact ? 5 : ROW_CAP;
  const steps = compact ? NARROW_COMPACT_PX : rule === null ? [...NARROW_PX, 80] : NARROW_PX;
  for (const cap of steps) {
    if (rowCount(best) <= rowCap) break;
    const next = pack(cap);
    if (rowCount(next) < rowCount(best)) best = next;
  }
  return best;
}

type Tick = { key: string; label: string; time: number };

function monthStarts(min: number, max: number) {
  const first = new Date(min);
  const ticks: { year: number; month: number; time: number }[] = [];
  let year = first.getUTCFullYear();
  let month = first.getUTCMonth();
  for (;;) {
    const time = Date.UTC(year, month, 1);
    if (time >= max) return ticks;
    if (time >= min) ticks.push({ year, month, time });
    month += 1;
    if (month > 11) {
      month = 0;
      year += 1;
    }
  }
}

/** Month ticks under about two years, year ticks beyond; the first partial period is never labelled. */
function axisTicks(min: number, max: number, plotPx: number): Tick[] {
  if (max - min < MONTH_TICK_RANGE) {
    const months = monthStarts(min, max);
    const monthPx = plotPx / Math.max((max - min) / (30.4 * DAY), 1);
    const step = Math.max(1, Math.ceil(TICK_GAP_PX / monthPx));
    // The year is written on the first tick drawn in each calendar year: a step of two or more
    // months can skip January, and the reader must still see where the year turns.
    return months
      .filter((_, at) => at % step === 0)
      .map(({ year, month, time }, at, kept) => ({
        key: `${String(year)}-${String(month + 1).padStart(2, "0")}`,
        label:
          kept[at - 1]?.year !== year
            ? periodLabel(`${String(year)}-${String(month + 1).padStart(2, "0")}`)
            : (MONTHS[month] ?? ""),
        time,
      }));
  }
  const first = new Date(min).getUTCFullYear();
  const last = new Date(max).getUTCFullYear();
  const years = Array.from({ length: last - first + 2 }, (_, at) => first + at).filter(
    (year) => Date.UTC(year, 0, 1) >= min && Date.UTC(year, 0, 1) < max,
  );
  const step = Math.max(1, Math.ceil(years.length / Math.max(2, Math.floor(plotPx / TICK_GAP_PX))));
  return years
    .filter((_, at) => at % step === 0)
    .map((year) => ({ key: String(year), label: String(year), time: Date.UTC(year, 0, 1) }));
}

type TickLabel = { key: string; label: string; left: string };

/**
 * Where each tick's text sits. A label that would run past the plot's right edge slides left to
 * stay inside it; if that would touch the label before it, the label is left off (its line stays).
 */
function tickLabels(ticks: Tick[], min: number, range: number, plotPx: number, measure: Measure) {
  let end = -Infinity;
  return ticks.flatMap(({ key, label, time }): TickLabel[] => {
    const at = ((time - min) / range) * plotPx;
    const width = Math.ceil(measure(label, "tick")) + TICK_PAD_PX;
    const left = Math.min(at, plotPx + BOUND_PX - width);
    if (left < end + TICK_LABEL_GAP_PX) return [];
    end = left + width;
    const slid = left < at;
    return [{ key, label, left: slid ? `${String(left)}px` : `${String((at / plotPx) * 100)}%` }];
  });
}

/** The plot's measured width; the fallback holds until the browser reports one. */
function usePlotWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [px, setPx] = useState(FALLBACK_PX);
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const read = () => {
      if (element.clientWidth > 0) setPx(element.clientWidth);
    };
    read();
    const observer = new ResizeObserver(read);
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  return [ref, px] as const;
}

function EventLabel({
  event,
  side,
  period,
  px,
  shift,
  crossed,
}: {
  event: EventRecord;
  side: Side;
  period: boolean;
  px: number;
  shift: number;
  crossed: boolean;
}) {
  return (
    <span
      aria-hidden="true"
      data-event-label=""
      data-label-side={side}
      className={cx(
        "pointer-events-none absolute flex items-baseline gap-1.5 overflow-hidden whitespace-nowrap",
        // A label beside its mark sits on the tile's own surface, so the as-of rule and the tick
        // lines pass behind its text, not through it.
        side !== "inside" && !crossed && "bg-surface-card",
        side === "inside" && "top-1/2 left-1.5 -translate-y-1/2 text-caption",
        side === "below" &&
          cx("top-[calc(50%+48px)] -translate-y-1/2 text-left", period ? "left-0" : "left-1/2"),
        side === "left" && "top-1/2 right-full mr-1.5 -translate-y-1/2 flex-row-reverse text-right",
        side === "right" && "top-1/2 left-full ml-1.5 -translate-y-1/2 text-left",
      )}
      style={{
        maxWidth: `${String(px)}px`,
        ...(shift ? { marginLeft: `${String(shift)}px` } : {}),
      }}
    >
      <span
        className={cx(
          "flex-none font-mono text-text-small-strong tabular-nums",
          side !== "inside" && "text-caption",
        )}
      >
        {eventDateLabel(event.date)}
      </span>
      <span
        className={cx(
          "min-w-0 truncate font-medium text-text-primary",
          side !== "inside" && "text-small",
        )}
      >
        {event.event}
      </span>
    </span>
  );
}

function EventButton({
  item,
  rowId,
  plotPx,
  tabStop,
  onFocus,
  onSelect,
}: {
  item: Placed;
  rowId: string;
  plotPx: number;
  /** Whether Tab stops here: one event of the axis does, and the arrow keys reach the rest. */
  tabStop: boolean;
  onFocus: () => void;
  onSelect: () => void;
}) {
  const { event, start, width, row, side, labelPx, shift, crossed } = item;
  const { date, precision, status, category } = event;
  const period = isPeriod(event);
  return (
    <button
      type="button"
      aria-label={`${event.event}, ${eventDateLabel(date)}, ${precision}, ${status}`}
      aria-controls={rowId}
      data-event-category={category}
      data-event-precision={precision}
      data-event-shape={period ? "span" : "mark"}
      data-event-stop=""
      tabIndex={tabStop ? 0 : -1}
      onFocus={onFocus}
      title={`${event.event} · ${eventDateLabel(date)}`}
      className={cx(
        "group absolute flex h-11 cursor-pointer items-center rounded-ds-sm focus-visible:ring-2 focus-visible:ring-focus",
        period
          ? "min-w-8 max-[480px]:min-w-11"
          : "w-8 -translate-x-1/2 justify-center max-[480px]:w-11",
      )}
      style={{
        left: `${String(start)}%`,
        top: `${String(row * ROW_PX + 4)}px`,
        ...(period ? { width: `${String(width)}%` } : {}),
      }}
      onClick={onSelect}
    >
      {period ? (
        <span
          data-span-bar=""
          className={cx(
            "absolute left-0 h-4 rounded-ds-xs border group-hover:ring-2 group-hover:ring-focus",
            SPAN_STYLE[category],
          )}
          style={{ width: `${String((width / 100) * plotPx)}px` }}
        />
      ) : (
        <span className="flex rounded-ds-full p-1.5 group-hover:ring-2 group-hover:ring-focus">
          <Mark category={category} />
        </span>
      )}
      <EventLabel
        event={event}
        side={side}
        period={period}
        px={labelPx}
        shift={shift}
        crossed={crossed}
      />
    </button>
  );
}

/** Both ends of the drawn range; a zero-width range is padded for geometry only, never printed. */
function axisRange(events: EventRecord[], asOf: number | null) {
  const times = [
    ...events.flatMap((event) => [event.from, endOf(event)]),
    ...(asOf === null ? [] : [asOf]),
  ];
  const low = Math.min(...times);
  const high = Math.max(...times);
  const padded = high === low;
  const min = padded ? low - PAD_DAYS * DAY : low;
  const max = padded ? high + PAD_DAYS * DAY : high;
  return { min, max, range: max - min };
}

/**
 * Separate a small historical prefix (1-3 events) separated from the main cluster by a >25-year
 * empty gap when total span exceeds 40 years, so ancient outliers do not compress recent events.
 */
function splitAncientOutliers(events: EventRecord[], asOfTime: number | null) {
  if (events.length < 2) return { earlier: [] as EventRecord[], main: events };
  const sorted = [...events].sort((a, b) => a.from - b.from || a.to - b.to || a.index - b.index);
  const minStart = sorted[0]?.from ?? 0;
  const maxEnd = Math.max(...sorted.map(endOf));
  if (maxEnd - minStart <= OUTLIER_MIN_SPAN) {
    return { earlier: [] as EventRecord[], main: events };
  }
  const limit = Math.min(MAX_OUTLIER_PREFIX, sorted.length - 1);
  let prefixLen = 0;
  let prefixMaxEnd = -Infinity;
  for (let k = 1; k <= limit; k += 1) {
    const candidate = sorted[k - 1];
    const next = sorted[k];
    if (!candidate || !next || candidate.category !== "Historical") break;
    prefixMaxEnd = Math.max(prefixMaxEnd, endOf(candidate));
    const gap = next.from - prefixMaxEnd;
    const asOfClear = asOfTime === null || asOfTime - prefixMaxEnd > OUTLIER_MIN_GAP;
    if (gap > OUTLIER_MIN_GAP && asOfClear) prefixLen = k;
  }
  if (prefixLen === 0) return { earlier: [] as EventRecord[], main: events };
  const earlier = sorted.slice(0, prefixLen);
  const earlierIds = new Set(earlier.map((event) => event.index));
  return { earlier, main: events.filter((event) => !earlierIds.has(event.index)) };
}

function AxisBreakGlyph() {
  return (
    <svg
      viewBox="0 0 14 20"
      width={14}
      height={20}
      aria-hidden="true"
      data-axis-break="earlier"
      className="shrink-0 text-text-tertiary"
    >
      <path
        d="M2 17L7 3M7 17L12 3"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

function EarlierEventButton({
  event,
  rowId,
  tabStop,
  onFocus,
  onSelect,
}: {
  event: EventRecord;
  rowId: string;
  tabStop: boolean;
  onFocus: () => void;
  onSelect: () => void;
}) {
  const { date, precision, status, category } = event;
  return (
    <button
      type="button"
      aria-label={`${event.event}, ${eventDateLabel(date)}, ${precision}, ${status}`}
      aria-controls={rowId}
      data-event-category={category}
      data-event-precision={precision}
      data-event-shape={isPeriod(event) ? "span" : "mark"}
      data-event-stop=""
      data-earlier-event=""
      tabIndex={tabStop ? 0 : -1}
      onFocus={onFocus}
      onClick={onSelect}
      title={`${event.event} · ${eventDateLabel(date)}`}
      className="flex min-h-8 w-full cursor-pointer flex-col items-start gap-0.5 rounded-ds-sm px-1.5 py-1 text-left hover:bg-surface-subtle focus-visible:ring-2 focus-visible:ring-focus max-[480px]:min-h-11"
    >
      <span className="flex w-full items-center gap-1.5">
        <Mark category={category} />
        <span className="font-mono text-caption whitespace-nowrap text-text-small-strong tabular-nums">
          {eventDateLabel(date)}
        </span>
      </span>
      <span className="w-full truncate text-small leading-tight font-medium text-text-primary">
        {event.event}
      </span>
    </button>
  );
}

/** `text` is the date as recorded; `label`, when given, is how the rule's words write it. */
type AsOf = { time: number; text: string; label?: string };
type Range = ReturnType<typeof axisRange>;

const STEP: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/**
 * The arrow keys move between the events of the axis in the order they are drawn, Home and End
 * go to the first and last, so the whole axis is one Tab stop and the table after it is one more.
 */
function moveBetweenEvents(press: KeyboardEvent<HTMLElement>) {
  const from =
    press.target instanceof HTMLElement ? press.target.closest("[data-event-stop]") : null;
  if (!from) return;
  const stops = [...press.currentTarget.querySelectorAll<HTMLElement>("[data-event-stop]")];
  const at = stops.indexOf(from as HTMLElement);
  const to =
    press.key === "Home"
      ? 0
      : press.key === "End"
        ? stops.length - 1
        : Object.hasOwn(STEP, press.key)
          ? at + (STEP[press.key] ?? 0)
          : -1;
  const next = stops[to];
  if (at === -1 || !next || next === from) return;
  press.preventDefault();
  next.focus();
}

function HorizontalAxis({
  events,
  earlier,
  asOf,
  hidden,
  label,
  range: { min, max, range },
  words,
  rowId,
  onSelect,
  minPlotPx,
}: {
  events: EventRecord[];
  earlier: EventRecord[];
  asOf: AsOf | null;
  hidden: ReadonlySet<Category>;
  label: string;
  range: Range;
  words: ReturnType<typeof recordedRange>;
  rowId: (index: number) => string;
  onSelect: (index: number) => void;
  minPlotPx: number;
}) {
  const [plot, plotPx] = usePlotWidth();
  const [historicalExpanded, setHistoricalExpanded] = useState(false);
  const historicalLaneId = useId();
  const { measure, probes } = useTextWidth();
  const hasBreak = earlier.length > 0;
  const shownEarlier = earlier.filter((event) => !hidden.has(event.category));
  const x = (time: number) => ((time - min) / range) * 100;
  const rule = asOf === null ? null : (x(asOf.time) / 100) * plotPx;
  const lanes = EVENT_LANES.filter(
    (lane) =>
      !hidden.has(lane) &&
      (events.some((event) => event.category === lane) ||
        (lane === "Historical" && shownEarlier.length > 0)),
  ).map((lane) => {
    const placed = place(
      events.filter((event) => event.category === lane),
      min,
      range,
      plotPx,
      measure,
      rule,
    );
    const rows = rowCount(placed);
    const laneEarlier = lane === "Historical" ? shownEarlier : [];
    const canCollapse = lane === "Historical" && rows > HISTORICAL_ROW_CAP;
    const collapsed = canCollapse && !historicalExpanded;
    const visibleRows = collapsed ? HISTORICAL_ROW_CAP : rows;
    const visiblePlaced = collapsed ? placed.filter((item) => rowsOf(item) <= visibleRows) : placed;
    return { lane, laneEarlier, placed, visiblePlaced, visibleRows, canCollapse };
  });
  const ticks = axisTicks(min, max, plotPx);
  const labelled = tickLabels(ticks, min, range, plotPx, measure);
  const drawn = lanes.flatMap(({ laneEarlier, visiblePlaced }) => [
    ...laneEarlier.map(({ index }) => index),
    ...visiblePlaced.map(({ event }) => event.index),
  ]);
  const [focused, setFocused] = useState<number | null>(null);
  const stop = focused !== null && drawn.includes(focused) ? focused : drawn[0];
  const asOfText = asOf ? `As of ${asOf.label ?? periodLabel(asOf.text, { kind: "as-of" })}` : "";
  const asOfWidth = asOf ? Math.ceil(measure(asOfText, "tick")) + 16 : 0;
  const asOfAtPx = asOf !== null ? (x(asOf.time) / 100) * plotPx : 0;
  const right =
    asOf !== null &&
    (x(asOf.time) > 80 || (asOfAtPx + asOfWidth > plotPx && asOfAtPx >= asOfWidth - BOUND_PX));
  const minWidthStyle = hasBreak
    ? minPlotPx > 0
      ? { minWidth: `${String(minPlotPx + EARLIER_COL_PX)}px` }
      : { minWidth: "0px" }
    : minPlotPx === DEFAULT_MIN_PLOT_PX
      ? undefined
      : { minWidth: `${String(minPlotPx)}px` };
  const firstEarlier = eventDateLabel(earlier[0]?.date ?? "");
  const lastEarlier = eventDateLabel(earlier.at(-1)?.date ?? "");
  const earlierSpanLabel =
    firstEarlier === lastEarlier ? firstEarlier : `${firstEarlier}–${lastEarlier}`;
  return (
    <>
      <div
        role="group"
        aria-label={label}
        className="w-full min-w-0 overflow-x-auto rounded-ds-sm outline-focus-ring focus-visible:outline-2"
        data-testid="event-axis"
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        tabIndex={0}
      >
        {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions */}
        <div
          className={cx(
            "relative",
            !hasBreak && minPlotPx === DEFAULT_MIN_PLOT_PX && "min-w-[720px]",
          )}
          style={minWidthStyle}
          onKeyDown={moveBetweenEvents}
        >
          {probes}
          <div
            aria-hidden="true"
            className={cx(
              "pointer-events-none absolute top-0 right-0 bottom-7",
              !hasBreak && "left-28",
            )}
            style={hasBreak ? { left: "16rem" } : undefined}
          >
            <div className="absolute inset-y-0 right-4 left-4">
              {ticks.map(({ key, time }) => (
                <div
                  key={key}
                  data-axis-tick={key}
                  className="absolute inset-y-0 border-l border-border-hairline"
                  style={{ left: `${String(x(time))}%` }}
                />
              ))}
            </div>
          </div>
          {asOf ? (
            <div
              aria-hidden="true"
              className={cx(
                "pointer-events-none absolute top-11 right-0 bottom-7",
                !hasBreak && "left-28",
              )}
              style={hasBreak ? { left: "16rem" } : undefined}
            >
              <div className="absolute inset-y-0 right-4 left-4">
                <div
                  data-as-of-rule={asOf.text}
                  className="absolute inset-y-0 border-l-2 border-action"
                  style={{ left: `${String(x(asOf.time))}%` }}
                />
              </div>
            </div>
          ) : null}
          <div className="relative flex h-6 items-end text-caption text-text-small-strong">
            <span className="w-28 flex-none" />
            {hasBreak ? (
              <div
                data-earlier-column=""
                className="flex h-full w-36 flex-none items-end justify-between border-r border-dashed border-border-hairline px-2"
              >
                <span>Earlier</span>
                <AxisBreakGlyph />
              </div>
            ) : null}
            <div ref={plot} className="relative mx-4 h-full flex-1">
              {labelled.map(({ key, label: tick, left }) => (
                <span
                  key={key}
                  data-axis-tick-label={key}
                  className="absolute bottom-0 pl-1 whitespace-nowrap tabular-nums"
                  style={{ left }}
                >
                  {tick}
                </span>
              ))}
            </div>
          </div>
          {asOf ? (
            <div className="relative flex h-5 items-center text-caption font-medium text-text-small-strong">
              <span className="w-28 flex-none" />
              {hasBreak ? (
                <span className="h-full w-36 flex-none border-r border-dashed border-border-hairline" />
              ) : null}
              <div className="relative mx-4 h-full flex-1">
                <span
                  data-as-of-side={right ? "left" : "right"}
                  className={cx(
                    "absolute top-1/2 -translate-y-1/2 rounded-ds-xs bg-surface-card leading-none whitespace-nowrap",
                    right ? "-translate-x-full pr-2" : "pl-2",
                  )}
                  style={{ left: `${String(x(asOf.time))}%` }}
                >
                  {asOfText}
                </span>
              </div>
            </div>
          ) : null}
          {lanes.flatMap((item) => {
            const { lane, laneEarlier, placed, visiblePlaced, visibleRows, canCollapse } = item;
            const laneHeight = Math.max(visibleRows, laneEarlier.length) * ROW_PX + 8;
            const group = (
              <div
                key={lane}
                id={canCollapse ? historicalLaneId : undefined}
                role="group"
                aria-label={`${lane} lane`}
                className="flex border-t border-border-hairline"
                style={{ height: `${String(laneHeight)}px`, minHeight: `${String(laneHeight)}px` }}
              >
                <span className="sticky left-0 z-10 flex h-12 w-28 flex-none items-center gap-1.5 bg-surface-card text-small text-text-small-strong">
                  <Mark category={lane} />
                  {lane}
                </span>
                {hasBreak ? (
                  <div
                    data-earlier-lane={lane}
                    className="flex w-36 flex-none flex-col justify-start gap-1 border-r border-dashed border-border-hairline px-2 pt-1.5"
                  >
                    {laneEarlier.map((event) => (
                      <EarlierEventButton
                        key={event.index}
                        event={event}
                        rowId={rowId(event.index)}
                        tabStop={event.index === stop}
                        onFocus={() => {
                          setFocused(event.index);
                        }}
                        onSelect={() => {
                          onSelect(event.index);
                        }}
                      />
                    ))}
                  </div>
                ) : null}
                <div className="relative mx-4 flex-1">
                  {visiblePlaced.map((item) => (
                    <EventButton
                      key={item.event.index}
                      item={item}
                      rowId={rowId(item.event.index)}
                      plotPx={plotPx}
                      tabStop={item.event.index === stop}
                      onFocus={() => {
                        setFocused(item.event.index);
                      }}
                      onSelect={() => {
                        onSelect(item.event.index);
                      }}
                    />
                  ))}
                </div>
              </div>
            );
            if (!canCollapse) return [group];
            const total = placed.length + laneEarlier.length;
            return [
              group,
              <button
                key={historicalLaneId}
                type="button"
                aria-expanded={historicalExpanded}
                aria-controls={historicalLaneId}
                className="sticky left-0 min-h-8 cursor-pointer bg-surface-card px-2 text-small text-text-link underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-focus-ring max-[480px]:min-h-11"
                onClick={() => {
                  setHistoricalExpanded((open) => !open);
                }}
              >
                {historicalExpanded
                  ? `Show fewer historical events (${String(total)} shown)`
                  : `Show all ${String(total)} historical events (${String(placed.length - visiblePlaced.length)} more)`}
              </button>,
            ];
          })}
          <div className="relative flex h-7 items-center border-t border-border-hairline text-caption text-text-small-strong">
            <span className="w-28 flex-none">{words ? "Axis range" : null}</span>
            {hasBreak ? (
              <span className="flex h-full w-36 flex-none items-center border-r border-dashed border-border-hairline px-2 font-mono tabular-nums">
                {earlierSpanLabel}
              </span>
            ) : null}
            {words ? (
              <div className="mx-4 flex flex-1 justify-between font-mono tabular-nums">
                <span data-axis-end="start">{words.first}</span>
                <span data-axis-end="end">{words.last}</span>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </>
  );
}

/**
 * The calendar on one true time axis: a lane per recorded status category, x proportional to
 * date, every event labelled with its date and name. A day event is a mark; an event with only a
 * period is a span of the recorded width. Narrower containers scroll sideways inside the frame.
 */
export function EventAxis({
  events,
  asOf,
  rowId,
  onSelect,
  minPlotPx = DEFAULT_MIN_PLOT_PX,
}: {
  events: EventRecord[];
  /** The run's as-of date as a timestamp and its text, already validated. */
  asOf: AsOf | null;
  rowId: (index: number) => string;
  onSelect: (index: number) => void;
  /** The least plot width in px; below it the axis scrolls sideways. 0 follows the container. */
  minPlotPx?: number;
}) {
  const [hidden, setHidden] = useState<ReadonlySet<Category>>(new Set());
  const toggle = (category: Category) => {
    setHidden((prev) => {
      const next = new Set(prev);
      if (!next.delete(category)) next.add(category);
      return next;
    });
  };
  const { earlier, main } = splitAncientOutliers(events, asOf?.time ?? null);
  const range = axisRange(main, asOf?.time ?? null);
  const count = events.length === 1 ? "1 event" : `${String(events.length)} events`;
  const words = recordedRange(events);
  const mainWords = recordedRange(main);
  // An as-of date outside the main events draws the axis past them, so their ends are not the axis ends.
  const outside =
    asOf !== null &&
    main.length > 0 &&
    (asOf.time < Math.min(...main.map((event) => event.from)) ||
      asOf.time > Math.max(...main.map(endOf)));
  const ends = outside ? null : mainWords;
  const label = `Events on a time axis: ${count}${words ? `, ${words.first} to ${words.last}` : ""}`;
  const shown = events.filter((event) => !hidden.has(event.category));
  return (
    <div className="grid w-full min-w-0 gap-3">
      <Legend events={events} hidden={hidden} onToggle={toggle} />
      {shown.length ? null : (
        <p role="status" className="text-small text-text-small-strong">
          No categories are selected.
        </p>
      )}
      <HorizontalAxis
        events={main}
        earlier={earlier}
        asOf={asOf}
        hidden={hidden}
        label={label}
        range={range}
        words={ends}
        rowId={rowId}
        onSelect={onSelect}
        minPlotPx={minPlotPx}
      />
      {words && !ends ? (
        <p data-events-span="" className="text-caption text-text-small-strong">
          {`Events from ${words.first} to ${words.last}`}
        </p>
      ) : null}
    </div>
  );
}
