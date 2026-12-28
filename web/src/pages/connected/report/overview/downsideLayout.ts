import { displayMinus, displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { isFractionMeasure } from "../downsideReferences";
import { ticks } from "../../visuals/visualData";
import { textWidth, thinTicks, wrapText } from "./chartText";
import { figureText, readerCell } from "./notes";
import { measureName } from "../Downside";
import { panelScale, stressLabel, type DownsidePanel } from "./stressData";

/**
 * The downside figure, drawn at its frame's own width (one user unit a pixel). The case names sit
 * in the first `names` pixels; each panel is one measure on its own scale, at least `panel` wide,
 * as many side by side as fit and the rest below. `line` is one line of 12 px text.
 */
export const DOWNSIDE = {
  width: 524,
  names: 132,
  panel: 180,
  gutter: 20,
  line: 15,
  row: 30,
  bar: 12,
  foot: 26,
  labels: 48,
  /** The case's colour swatch, and the gap between it and the name. */
  swatch: 10,
  swatchGap: 4,
} as const;

const MONEY_COMPANION = /^-?[\d.,]+(?: \(-?[A-Z]{3} ?[\d.,]+(?: ?(?:millions?|m))?\))?$/u;
const BARE_FRACTION = /^-?\d[\d,]*(?:\.\d+)?$/u;

/**
 * A money or declared-fraction cell whose words go beyond its figure: a money cell beyond one
 * bracketed rounded companion, a fraction cell beyond the bare number.
 */
export function qualifiedFigure(measure: string, text: string) {
  // Trailing citations are set aside first: they are Evidence's, not a qualification.
  const written = (readerCell(text) ?? text).trim().replaceAll("−", "-");
  if (isFractionMeasure(measure)) return !BARE_FRACTION.test(written);
  const unit = /\(([^()]+)\)$/.exec(measure.trim())?.[1] ?? "";
  return moneyCode(unit) !== undefined && !MONEY_COMPANION.test(written);
}

/**
 * A fraction panel's axis ticks, labelled in percent at the step's own precision (a step of
 * 0.0001 reads 0.01%), so a narrow range keeps distinct labels and none is in exponent notation.
 */
function percentTicks(values: (number | null)[]) {
  const scale = ticks(values, false);
  const gap = Math.abs((scale[1]?.value ?? 0) - (scale[0]?.value ?? 0)) * 100;
  let places = 0;
  while (
    places < 20 &&
    gap > 0 &&
    Math.abs(gap * 10 ** places - Math.round(gap * 10 ** places)) > 1e-6 * gap * 10 ** places
  ) {
    places += 1;
  }
  const format = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: places,
  });
  return scale.map((tick) => {
    const magnitude = `${format.format(Math.abs(tick.value) * 100)}%`;
    return { ...tick, label: tick.value < 0 ? displayMinus(magnitude, "inline") : magnitude };
  });
}

/**
 * A cell's figure as the Overview draws it: a money or declared-fraction measure through
 * `displayNumber` (-5.1250 in "USD millions" is –$5m, 0.0756 in a fraction is 7.6%, as on the
 * Downside page); every other measure as written. The written
 * value stays in the trace drawer.
 */
export function stressFigure(measure: string, text: string) {
  const figure = figureText(stressLabel(text));
  const unit = /\(([^()]+)\)$/.exec(measure.trim())?.[1] ?? "";
  const fraction = isFractionMeasure(measure);
  if (!fraction && !moneyCode(unit)) return figure;
  // The written value leads and a rounded companion may follow in brackets: "-5.1250 (−USD 5.13 million)".
  // The ";" alternative is a guard: a placed cell has no words after a semicolon (they make it a
  // stated-not-drawn gap), so it is not reached for one.
  const written = (figure.split(/;| \(/u)[0] ?? figure).trim().replaceAll("−", "-");
  return displayNumber(written, fraction ? "fraction" : unit);
}

/** Where a case's name starts: after its swatch and the gap. */
export const NAME_INDENT = DOWNSIDE.swatch + DOWNSIDE.swatchGap;

/** How many panels sit side by side in a frame `width` pixels wide: at least one. */
export function perRow(width: number) {
  const room = width - DOWNSIDE.names;
  return Math.max(1, Math.floor((room + DOWNSIDE.gutter) / (DOWNSIDE.panel + DOWNSIDE.gutter)));
}

/** A panel `room` pixels wide: its head in lines, room right of the bars for its values as
 * written (each in lines that fit), the bars' room, and its axis. */
function panelLayout(panel: DownsidePanel, room: number) {
  const longest = Math.max(
    0,
    ...panel.cells.map((cell) =>
      cell.value === null ? 0 : textWidth(stressFigure(panel.measure, cell.text), "mono"),
    ),
  );
  const labels = Math.min(Math.max(DOWNSIDE.labels, longest + 8), room / 2);
  const bars = room - labels;
  const values = panel.cells.map((cell) => cell.value);
  const scale = isFractionMeasure(panel.measure) ? percentTicks(values) : ticks(values, false);
  const low = scale[0]?.value ?? panel.min;
  const top = scale.at(-1)?.value ?? panel.max;
  const { zero, at } = panelScale({ ...panel, min: low, max: top }, bars);
  return {
    panel,
    room,
    head: wrapText(measureName(panel.measure), room),
    values: panel.cells.map((cell) =>
      cell.value === null
        ? []
        : wrapText(stressFigure(panel.measure, cell.text), labels - 8, "mono"),
    ),
    bars,
    zero,
    at,
    // A panel with no figure placed on it has no scale to read: no axis is drawn for it.
    axis: panel.cells.some((cell) => cell.value !== null)
      ? thinTicks(
          scale.map((tick) => ({ label: tick.label, x: at(tick.value), value: tick.value })),
          bars,
        )
      : [],
  };
}

export type PanelLayout = ReturnType<typeof panelLayout>;

/** One row of panels across `width` pixels: each panel's layout and where it starts, the case
 * names in lines, and the heights every panel in the row shares. */
export function rowLayout(
  names: readonly string[],
  panels: readonly DownsidePanel[],
  width: number,
) {
  const room = (width - DOWNSIDE.names - DOWNSIDE.gutter * (panels.length - 1)) / panels.length;
  const laid = panels.map((panel, at) => ({
    ...panelLayout(panel, room),
    x: DOWNSIDE.names + at * (room + DOWNSIDE.gutter),
  }));
  const nameLines = names.map((name) => wrapText(name, DOWNSIDE.names - 8 - NAME_INDENT));
  const most = Math.max(
    1,
    ...nameLines.map((lines) => lines.length),
    ...laid.flatMap(({ values }) => values.map((lines) => lines.length)),
  );
  const head = DOWNSIDE.line * Math.max(1, ...laid.map(({ head: lines }) => lines.length)) + 8;
  const row = Math.max(DOWNSIDE.row, DOWNSIDE.line * most + 12);
  return {
    room,
    panels: laid,
    nameLines,
    head,
    row,
    height: head + names.length * row + DOWNSIDE.foot,
  };
}

/** Where a case's gap mark and word go in a panel `room` wide: by zero, the word on the side it
 * fits, in lines when it fits neither. */
export function gapPlace(word: string, zero: number, room: number) {
  const mark = zero + 28 <= room ? zero : Math.max(0, zero - 28);
  const right = room - (mark + 34);
  const left = mark - 6;
  const fits = (space: number) => textWidth(word) <= space;
  const side = fits(right) || (!fits(left) && right >= left) ? "right" : "left";
  const space = side === "right" ? right : left;
  return {
    mark,
    side,
    x: side === "right" ? mark + 34 : left,
    lines: fits(space) ? [word] : wrapText(word, space),
  } as const;
}
