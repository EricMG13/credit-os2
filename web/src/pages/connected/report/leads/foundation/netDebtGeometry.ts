import { periodLabel } from "@/utils/periodLabel";
import { unitLabel, writtenUnit } from "../../../publishedReport";
import { LINE, SIZE, gapSlotHeight, niceAxis, textWidth, wrap, type NiceAxis } from "../kit/marks";
import { group, type Reading } from "../kit/numbers";
import type { LiquidityPeriod, NetDebtPeriod, NetDebtView, ProForma } from "./foundationData";
import { isReported, latestReportedItem } from "../kit/tables";
import { written } from "./periodsData";

const safeText = written;

// The words and positions of the net debt tile. Every figure drawn is one the handoff states; the
// bars place stated numbers and never make them add up; nothing here prints a sum or an equation.

/** A cell as the page writes it: the figure grouped, or a gap or words exactly as written. */
const words = (cell: Reading) => (cell.kind === "number" ? group(cell.text) : safeText(cell.text));

/** A figure outside the tile's reporting unit carries its own unit wherever it is shown. */
function moneyWords(cell: Reading, rowUnit: string, tileUnit: string) {
  const text = words(cell);
  return cell.kind === "number" && unitLabel(rowUnit) !== tileUnit
    ? writtenUnit(text, rowUnit || "(unit not stated)")
    : text;
}

/** A ratio cell: "4.88x", or the gap or words as written. */
const ratioWords = (cell: Reading | null) =>
  cell === null ? "not stated" : cell.kind === "number" ? `${group(cell.text)}x` : words(cell);

/** A date as written, the stated gap with its reason included; null when the cell is empty. */
const dateWords = (cell: Reading) => (cell.text.trim() ? safeText(cell.text) : null);

/** The most pro forma net debt bars the figure draws; more are the strip's marks and the table. */
const MOST_BARS = 2;

/**
 * The adjustments drawn as pro forma net debt bars: those in the net debt reporting unit,
 * in handoff order, only when there are at most two. All adjustments remain in the tables.
 */
export function proFormaBars(view: NetDebtView): ProForma[] {
  const priced = view.adjustments.filter(
    (item) => item.netDebt.kind === "number" && item.unit === view.unit,
  );
  return priced.length <= MOST_BARS ? priced : [];
}

/** "Net 16,278 · cash 3,472 · gross debt 19,750"; a stated gap as written, once when all share it. */
function periodReading(period: NetDebtPeriod) {
  const cells = [period.net, period.cash, period.gross];
  const [first] = cells;
  if (first && cells.every((cell) => cell.kind !== "number" && cell.text === first.text))
    return words(first);
  return [
    period.net.kind === "number" ? `Net ${words(period.net)}` : `Net debt ${words(period.net)}`,
    `cash ${words(period.cash)}`,
    `gross debt ${words(period.gross)}`,
  ].join(" · ");
}

/** "Net 22,967 · Special dividend … · 2024-10-18 · amount 4,348": the stated facts, no equation. */
function proFormaReading(item: ProForma) {
  const date = dateWords(item.date);
  return [
    `Net ${words(item.netDebt)}`,
    safeText(item.event),
    ...(date ? [date] : []),
    `amount ${words(item.amount)}`,
  ].join(" · ");
}

// ---------------------------------------------------------------------------------------------
// The bars
// ---------------------------------------------------------------------------------------------

const BREAK = 26;
const GAP_MAX = 156;
const value = (cell: Reading) => (cell.kind === "number" ? cell.value : null);
const maxWord = (t: string) => Math.max(0, ...t.split(/\s+/).map((w) => textWidth(w, SIZE.label)));
const vspan = (a: number, b: number) => ({ y: Math.min(a, b), height: Math.abs(b - a) });
type Tone = "prior" | "current" | "proForma";

function plotSlots(
  [l, r]: [number, number],
  [needL, needR]: [number, number],
  axis: NiceAxis,
  width: number,
  [top, height]: [number, number],
) {
  const gutter = Math.max(28, ...axis.ticks.map((t) => textWidth(t.label, SIZE.tick))) + 12;
  const gap = l > 0 && r > 0 ? BREAK : 0;
  const fullW = Math.max(width, Math.ceil(gutter + gap + l * needL + r * needR + 8));
  const room = fullW - gutter - gap - 8;
  const rSlot = r
    ? Math.min((room - l * needL) / r, Math.max(room / Math.max(1, l + r), needR))
    : 0;
  const lSlot = l ? (room - r * rSlot) / l : 0;
  const plotBottom = top + height;
  const y = (v: number) => axis.place(v, plotBottom, top);
  return {
    width: fullW,
    from: gutter,
    to: fullW - 8,
    breakAt: gap ? gutter + l * lSlot + BREAK / 2 : null,
    plotTop: top,
    plotBottom,
    y,
    base: y(0),
    ticks: axis.ticks.map((t) => ({ value: t.value, label: t.label, at: y(t.value) })),
    col: (at: number) => {
      const [cw, start] =
        at < l
          ? [lSlot, gutter + at * lSlot]
          : [rSlot, gutter + l * lSlot + gap + (at - l) * rSlot];
      return { start, width: cw, x: start + cw / 2 };
    },
  };
}

export type NetBar = ReturnType<typeof barsLayout>["bars"][number];

const needW = (min: number, texts: readonly string[]) =>
  Math.max(min, ...texts.map((t) => maxWord(t) + 12));

/** The net debt bars at `width`, periods left-to-right on X and amounts from zero on Y. */
export function barsLayout(view: NetDebtView, proForma: readonly ProForma[], width: number) {
  const segmented = (p: NetDebtPeriod) => {
    const [net, cash] = [value(p.net), value(p.cash)];
    return net !== null && cash !== null && net >= 0 && cash >= 0 ? net + cash : null;
  };
  const positions = [
    ...view.periods.flatMap((p) => [value(p.net), value(p.gross), segmented(p)]),
    ...proForma.map((item) => value(item.netDebt)),
  ].filter((v): v is number => v !== null);
  const axis = niceAxis(positions, { zero: true });
  const pfItems = proForma.flatMap((item) => {
    const pf = value(item.netDebt);
    return pf === null ? [] : [{ item, pf }];
  });
  const needL = needW(
    96,
    view.periods.flatMap((p) => [periodLabel(p.label), periodReading(p)]),
  );
  const needR = pfItems.length
    ? needW(96, ["Pro forma", ...pfItems.map(({ item }) => proFormaReading(item))])
    : 0;
  const n = view.periods.length;
  const hasNetGap = view.periods.some((p) => value(p.net) === null);
  const baseTop = view.periods.some((p) => value(p.cash) === null && value(p.net) !== null)
    ? 38
    : 24;
  const zeroRatio = axis.end / Math.max(1e-9, axis.end - axis.start);
  const minNetGap = 28;
  const top = hasNetGap && zeroRatio <= 0 ? baseTop + minNetGap + 8 : baseTop;
  const plotH =
    hasNetGap && zeroRatio > 0 ? Math.max(148, Math.ceil((minNetGap + 8) / zeroRatio)) : 148;
  const { col, ...frame } = plotSlots([n, pfItems.length], [needL, needR], axis, width, [
    top,
    plotH,
  ]);
  const { y, base: zero, plotTop, plotBottom } = frame;
  const base = latestReportedItem(view.periods, (period) => period.label);
  const reported = base ? value(base.net) : null;
  const colBox = (at: number, label: string, text: string, kind: Tone) => {
    const c = col(at);
    const bw = Math.min(44, Math.max(24, c.width * 0.44));
    return {
      label,
      kind,
      centre: c.x,
      x: c.x - bw / 2,
      width: bw,
      labelLines: wrap(periodLabel(label), Math.max(40, c.width - 8), SIZE.label),
      reading: wrap(text, Math.max(72, c.width - 8), SIZE.label),
      netGap: null as { y: number; height: number; reason: string } | null,
      cash: null as { y: number; height: number } | null,
      cashGap: null as { y: number; height: number; reason: string } | null,
      gross: null as number | null,
      seam: null as number | null,
    };
  };
  const bars = [
    ...view.periods.map((p, at) => {
      const [net, cash, gross] = [value(p.net), value(p.cash), value(p.gross)];
      const netGapH = Math.min(72, Math.max(28, zero - plotTop - 8));
      const cashTop = net !== null && net >= 0 ? y(net) : zero;
      const cashGapH = Math.min(28, Math.max(16, cashTop - plotTop - 2));
      return {
        ...colBox(at, p.label, periodReading(p), p === base ? "current" : "prior"),
        net: net === null ? null : { ...vspan(zero, y(net)), value: net },
        netGap: net === null ? { y: zero - netGapH, height: netGapH, reason: words(p.net) } : null,
        cash:
          net !== null && cash !== null && net >= 0 && cash >= 0
            ? vspan(y(net), y(net + cash))
            : null,
        cashGap:
          cash === null && net !== null
            ? { y: cashTop - 2 - cashGapH, height: cashGapH, reason: words(p.cash) }
            : null,
        gross: gross === null ? null : y(gross),
      };
    }),
    ...pfItems.map(({ item, pf }, index) => ({
      ...colBox(view.periods.length + index, "Pro forma", proFormaReading(item), "proForma"),
      net: { ...vspan(zero, y(pf)), value: pf },
      seam:
        reported !== null &&
        reported !== 0 &&
        Math.sign(reported) === Math.sign(pf) &&
        Math.abs(reported) < Math.abs(pf)
          ? y(reported)
          : null,
    })),
  ];
  const labelTop = plotBottom + (axis.start < 0 || positions.some((v) => v < 0) ? 22 : 18);
  const readingTop = labelTop + Math.max(1, ...bars.map((b) => b.labelLines.length)) * LINE + 4;
  return {
    ...frame,
    height: readingTop + Math.max(1, ...bars.map((b) => b.reading.length)) * LINE + 6,
    labelTop,
    readingTop,
    bars,
    axis,
  };
}

// ---------------------------------------------------------------------------------------------
// The leverage strip, liquidity and the table
// ---------------------------------------------------------------------------------------------

export type StripEntry = { label: string; cell: Reading | null; proForma: boolean };

/**
 * Net debt / EBITDA per period, then each stated adjustment's pro forma net leverage in handoff
 * order, each named; none is chosen or ranked.
 */
export function stripEntries(view: NetDebtView): StripEntry[] {
  return [
    ...view.leverageStrip.map((p) => ({ label: p.label, cell: p.cell, proForma: false })),
    ...view.adjustments.map((item) => ({
      label: `Pro forma · ${safeText(item.event)}`,
      cell: item.leverage,
      proForma: true,
    })),
  ];
}

/** True when the strip has at least two stated ratios to set against each other. */
export const stripDrawn = (entries: readonly StripEntry[]) =>
  entries.filter((entry) => entry.cell?.kind === "number").length > 1;

/** The stated ratios as a plain list: where the strip has fewer than two to set against each other. */
export const stripList = (entries: readonly StripEntry[]) =>
  entries.flatMap((entry) =>
    entry.cell?.kind === "number"
      ? [{ label: entry.label, text: `${group(entry.cell.text)}x` }]
      : [],
  );

export const stripGaps = (entries: readonly StripEntry[]) =>
  entries.flatMap((entry) =>
    entry.cell?.kind === "number" ? [] : [`${entry.label}: ${ratioWords(entry.cell)}`],
  );

export function stripReading(entries: readonly StripEntry[]) {
  const parts = entries.map(
    (entry) =>
      `${entry.proForma ? entry.label.replace(/^Pro forma · /, "pro forma ") : periodLabel(entry.label)} ${ratioWords(entry.cell)}`,
  );
  return `Net debt / EBITDA on its own scale: ${parts.join(", ")}.`;
}

export type StripRow = ReturnType<typeof stripLayout>["rows"][number];

/** The strip's columns at `width` px: periods left-to-right on X and multiples from zero on Y. */
export function stripLayout(
  raw: readonly StripEntry[],
  width: number,
  /** The periods the period order could not place: drawn last, never joined. */
  unplaced: readonly string[] = [],
) {
  const entries = [...raw.filter((e) => !e.proForma), ...raw.filter((e) => e.proForma)];
  const numbers = entries.flatMap((entry) =>
    entry.cell?.kind === "number" ? [entry.cell.value] : [],
  );
  const axis = niceAxis([0, ...numbers], { zero: true, suffix: "x" });
  const texts = entries.map((entry) =>
    entry.cell?.kind === "number" ? `${group(entry.cell.text)}x` : "",
  );
  const periods = entries.filter((entry) => !entry.proForma);
  const proFormas = entries.filter((e) => e.proForma);
  const capGap = (w: number) => Math.min(GAP_MAX, Math.max(48, w - 8));
  const needs = entries.map((e, at) => {
    const isNum = e.cell?.kind === "number";
    const v = isNum ? textWidth(texts[at] ?? "", SIZE.value) : 0;
    const g = isNum
      ? 0
      : Math.max(92, Math.min(GAP_MAX, textWidth(ratioWords(e.cell), SIZE.label) + 24));
    return Math.max(
      e.proForma ? 88 : 56,
      v + 12,
      g + 12,
      maxWord(e.proForma ? e.label : periodLabel(e.label)) + 12,
    );
  });
  const needL = periods.length ? Math.max(56, ...needs.slice(0, periods.length)) : 0;
  const needR = proFormas.length ? Math.max(88, ...needs.slice(periods.length)) : 0;
  const gapHeights = entries.map((e) =>
    e.cell?.kind === "number"
      ? 0
      : gapSlotHeight(capGap(e.proForma ? needR : needL), 28, ratioWords(e.cell)),
  );
  const maxGap = Math.max(0, ...gapHeights);
  const zeroRatio = axis.end / Math.max(1e-9, axis.end - axis.start);
  const top = maxGap > 0 && zeroRatio <= 0 ? 24 + maxGap + 8 : 24;
  const height =
    maxGap > 0 && zeroRatio > 0 ? Math.max(128, Math.ceil((maxGap + 8) / zeroRatio)) : 128;
  const [l, r] = [periods.length, proFormas.length];
  const { col, ...frame } = plotSlots([l, r], [needL, needR], axis, width, [top, height]);
  const labelTop = frame.plotBottom + (axis.start < 0 || numbers.some((v) => v < 0) ? 32 : 20);
  const current = latestReportedItem(periods, (entry) => entry.label);
  const rows = entries.map((entry, at) => {
    const c = col(at);
    const reading = entry.cell;
    const isNumber = reading?.kind === "number";
    const [gapW, gapH] = [capGap(c.width), gapHeights[at] ?? 0];
    const tone: Tone = entry.proForma ? "proForma" : entry === current ? "current" : "prior";
    return {
      entry,
      label: wrap(
        entry.proForma ? entry.label : periodLabel(entry.label),
        Math.max(40, c.width - 10),
        SIZE.label,
      ),
      x: c.x,
      y: isNumber ? frame.y(reading.value) : null,
      value: isNumber ? reading.value : null,
      valueText: isNumber ? (texts[at] ?? null) : null,
      gap: isNumber
        ? null
        : {
            x: c.x - gapW / 2,
            y: frame.base - gapH,
            width: gapW,
            height: gapH,
            reason: ratioWords(reading),
          },
      tone,
    };
  });
  const joins = rows.flatMap((row, at) => {
    const next = rows[at + 1];
    return next &&
      !unplaced.includes(row.entry.label) &&
      !unplaced.includes(next.entry.label) &&
      !row.entry.proForma &&
      !next.entry.proForma &&
      row.y !== null &&
      next.y !== null
      ? [{ from: at, to: at + 1 }]
      : [];
  });
  const latest = rows
    .filter((row) => !row.entry.proForma && isReported(row.entry.label) && row.y !== null)
    .at(-1);
  const firstProAt = rows.findIndex((row) => row.entry.proForma);
  return {
    ...frame,
    rows,
    height: labelTop + (Math.max(1, ...rows.map((r) => r.label.length)) - 1) * LINE + 8,
    labelTop,
    joins,
    reference:
      latest?.y != null && firstProAt >= 0
        ? { y: latest.y, from: col(firstProAt).start, to: frame.to }
        : null,
  };
}

/** A stated figure as written, and whether it is a number (a gap or words is drawn in the gap ink). */
export type Stated = { text: string; number: boolean };

const stated = (cell: Reading): Stated => ({ text: words(cell), number: cell.kind === "number" });

export type LiquidityLine = {
  label: string;
  /** The handoff's own stated total for the period, as written; null where it writes none. */
  total: Stated | null;
  cash: Stated | null;
  undrawn: Stated | null;
};

/** Liquidity per period: the stated total where the handoff writes one, and the stated parts. */
export function liquidityLines(view: NetDebtView): LiquidityLine[] {
  const parts = new Map<string, LiquidityPeriod>(view.liquidity.map((row) => [row.label, row]));
  const totals = view.liquidityTotal?.values ?? [];
  const labels = [
    ...view.liquidity.map((row) => row.label),
    ...totals.map((total) => total.label).filter((label) => !parts.has(label)),
  ];
  return labels.map((label) => {
    const row = parts.get(label);
    const total = totals.find((item) => item.label === label)?.cell ?? null;
    return {
      label,
      total: total ? stated(total) : null,
      cash: row ? { ...stated(row.cash), text: moneyWords(row.cash, row.unit, view.unit) } : null,
      undrawn: row
        ? { ...stated(row.undrawn), text: moneyWords(row.undrawn, row.unit, view.unit) }
        : null,
    };
  });
}

/** The bars' reading: every period's stated figures and the drawn pro forma's. */
export function barsReading(view: NetDebtView, proForma: readonly ProForma[]) {
  const periods = view.periods.map((p) => `${periodLabel(p.label)} ${periodReading(p)}`);
  const pro = proForma.map((item) => `pro forma ${proFormaReading(item)}`);
  return `Net debt, ${view.unit}, on one scale from zero: ${[...periods, ...pro].join("; ")}.`;
}

const NOT_APPLICABLE = "Not applicable";

/** The table view: every period, then every stated adjustment in handoff order. */
export function netDebtTable(view: NetDebtView) {
  return {
    caption: `Net debt, ${view.unit}`,
    headers: [
      "Period or adjustment",
      "Date",
      "Amount",
      "Gross debt",
      "Cash",
      "Net debt",
      "Net debt / EBITDA",
    ],
    rows: [
      ...view.periods.map((p) => [
        periodLabel(p.label),
        NOT_APPLICABLE,
        NOT_APPLICABLE,
        words(p.gross),
        words(p.cash),
        words(p.net),
        ratioWords(p.leverage),
      ]),
      ...view.adjustments.map((item) => [
        `Pro forma: ${safeText(item.event)}`,
        dateWords(item.date) ?? "Not stated",
        moneyWords(item.amount, item.reportingUnit, view.unit),
        "Not stated",
        "Not stated",
        moneyWords(item.netDebt, item.reportingUnit, view.unit),
        ratioWords(item.leverage),
      ]),
    ],
  };
}

/** One cell of the Adjustments table: its text as written, and whether it is a stated gap or words. */
type AdjustmentCell = { text: string; gap: boolean };

const cellOf = (cell: Reading): AdjustmentCell => ({
  text: words(cell),
  gap: cell.kind !== "number",
});

/** The compact Adjustments table: headed columns, every stated adjustment in handoff order. */
export function adjustmentsTable(view: NetDebtView) {
  return {
    caption: "Stated adjustments",
    headers: ["Adjustment", "Date", "Amount", "Pro forma net debt", "Pro forma net leverage"],
    rows: view.adjustments.map((item): AdjustmentCell[] => [
      { text: safeText(item.event), gap: false },
      dateWords(item.date) === null
        ? { text: "Not stated", gap: true }
        : {
            text: dateWords(item.date) ?? "",
            gap: /^Not (?:supplied|calculated)/i.test(item.date.text),
          },
      { ...cellOf(item.amount), text: moneyWords(item.amount, item.reportingUnit, view.unit) },
      { ...cellOf(item.netDebt), text: moneyWords(item.netDebt, item.reportingUnit, view.unit) },
      { ...cellOf(item.leverage), text: ratioWords(item.leverage) },
    ]),
  };
}
