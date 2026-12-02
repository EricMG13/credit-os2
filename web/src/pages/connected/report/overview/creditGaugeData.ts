import { compareDecimal, decimalText, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { blocked, type OutputEntry } from "../../publishedReport";
import type { GapReaderRow } from "../gapReader";
import type { ReportView } from "../../reportView";
import { changeSign, changeText, exactDifference, tone } from "../../signal";
import { foundationGaugeGaps } from "../leads/foundation/Gauges";
import { figureSource } from "./figureData";
import { basisNoteList } from "./notes";
import { entryOf, readSeries, timeline, type Point } from "./read";
import { headroomTests, type HeadroomTest } from "./stressData";

const RATIOS = {
  gross: ["leverage", /^Total debt \/ EBITDA$/, "Gross leverage", "leverage"],
  net: ["leverage", /^Net debt \/ EBITDA$/, "Net leverage", "net_leverage"],
  cover: ["interest cover", /^EBITDA \/ cash interest$/, "Interest cover", "coverage"],
} as const;

const CASH = ["liquidity", /^Cash$/, "Cash", "liquidity"] as const;
const UNDRAWN = [
  "liquidity",
  /^Undrawn committed facilities$/,
  "Undrawn facilities",
  "undrawn",
] as const;

type Descriptor = readonly [chart: string, heading: RegExp, label: string, direction: string];

export function overviewCreditReading(
  view: ReportView,
  metric: keyof typeof RATIOS | "cash" | "undrawn",
) {
  const [chart, heading, label, direction]: Descriptor =
    metric === "cash" ? CASH : metric === "undrawn" ? UNDRAWN : RATIOS[metric];
  const entry = entryOf(view, "CP-1");
  if (!entry || blocked(entry))
    return { entry, gap: "No financial foundation figures in this run." };
  const found = readSeries(entry, chart, heading, label);
  if ("reason" in found) return { entry, line: found.line, gap: found.reason };
  const selected = timeline(found.series, entry);
  if (!selected)
    return { entry, line: found.series.line, gap: "The reported periods could not be ordered." };
  const { latest, prior } = selected;
  const { unit } = found.series;
  return {
    entry,
    line: latest.line,
    unit,
    latest,
    prior,
    gap: latest.figure === null ? latest.cell || "No value stated." : undefined,
    change: yearChange(latest, prior, unit, direction),
    comparisonNote:
      latest.figure !== null && prior && (latest.basis ?? "").trim() !== (prior.basis ?? "").trim()
        ? "The written bases differ. No movement is drawn."
        : undefined,
  };
}

function yearChange(latest: Point, prior: Point | undefined, unit: string, direction: string) {
  if (latest.figure === null || !prior || prior.figure === null) return undefined;
  if ((latest.basis ?? "").trim() !== (prior.basis ?? "").trim()) return undefined;
  const difference = exactDifference(latest.figure, prior.figure);
  if (difference === null) return undefined;
  const text = changeText(difference, unit, {
    priorPeriod: prior.period,
    currentPeriod: latest.period,
    priorValue: prior.figure,
  });
  if (text === null) return undefined;
  const sign = changeSign(difference);
  if (sign === null) return undefined;
  return {
    text,
    sign: sign === 0 ? (0 as const) : sign > 0 ? (1 as const) : (-1 as const),
    tone: tone(direction, difference, latest.figure, prior.figure),
  };
}

/** The written labels that make a pro forma figure a net one: the label names it directly, or the
 * figure is bracketed inside the clause that is about the "net figure". The number is a multiple
 * ("6x") or a decimal that ends its clause, so years and money amounts are not read. */
const NET_PRO_FORMA = [
  /\b(?:pro forma net (?:leverage|debt ?\/ ?EBITDA)|net pro forma(?: leverage)?|net leverage pro forma)(?:\s+(?:of|is)\b|\s*[:=])?\s*(\d{1,2}(?:\.\d+)?\s*x\b|\d{1,2}\.\d+(?=\s*(?:[);,]|\.(?!\d)|$)))/giu,
  /\bnet figure\b(?:(?!\bgross\b)[^.;,()])*\(\s*pro forma\s+(\d{1,2}(?:\.\d+)?)(?:\s*x)?\s*\)/giu,
];

/** In the legacy CP-1 leverage table the basis cell belongs to both leverage columns, so only a
 * value the text labels as net is read; any other pro forma figure stays in the trace. */
export function statedNetProForma(point: Point | undefined) {
  const basis = point?.basis;
  if (!basis || point.figure === null) return null;
  const stated = NET_PRO_FORMA.flatMap((pattern) => [...basis.matchAll(pattern)]);
  return stated.length === 1 ? (stated[0]?.[1]?.replace(/\s*x$/i, "") ?? null) : null;
}

const ordinaryMaintenance = (test: HeadroomTest) =>
  /\bmaintenance\b/i.test(test.label) && !/\b(?:alternative|acquisition)\b/i.test(test.label);

function relativeRoom(test: HeadroomTest) {
  if (test.current.value === null) return null;
  const written = /^([+−-]?\d+(?:\.\d+)?)\s*(x|%)$/i.exec(test.headroom ?? "");
  const room = readDecimal(written?.[1] ?? "");
  const percent = written?.[2] === "%";
  const limit = readDecimal(percent ? "1" : test.threshold.text.replace(/\s*x$/i, ""));
  if (!room || !limit || limit.n <= 0n) return null;
  return { numerator: { ...room, n: room.n * (percent ? 1n : 100n) }, denominator: limit };
}

type RelativeRoom = NonNullable<ReturnType<typeof relativeRoom>>;

function compareRoom(a: RelativeRoom, b: RelativeRoom) {
  return compareDecimal(
    { n: a.numerator.n * b.denominator.n, places: a.numerator.places + b.denominator.places },
    { n: b.numerator.n * a.denominator.n, places: b.numerator.places + a.denominator.places },
  );
}

const HEADROOM_PLACES = 12;

/**
 * The headroom as a percentage of its limit, rounded down at twelve places. Both band edges
 * (5 and 15) sit on that grid, so rounding down never moves a value across an edge.
 */
function headroomPercent({ numerator, denominator }: RelativeRoom) {
  const scaled =
    numerator.n * 10n ** BigInt(denominator.places + HEADROOM_PLACES) -
    (numerator.n < 0n ? denominator.n * 10n ** BigInt(numerator.places) - 1n : 0n);
  return decimalText(scaled / (denominator.n * 10n ** BigInt(numerator.places)), HEADROOM_PLACES);
}

/** Use the closest stated test by relative headroom, or the ordinary maintenance level when
 * current comparisons are absent. Conditional incurrence limits cannot stand in for it. */
export function overviewCovenant(view: ReportView) {
  const source = figureSource(view, "CP-4", "Covenant headroom", "Legal & covenants");
  if (source.state === "gap") return { entry: source.entry, gap: source.reason };
  const written = headroomTests(source.table, source.descriptor) ?? [];
  // Every test's qualifier is kept, whichever test the gauge draws, and names the tests it is on.
  const qualifiers = basisNoteList(source.table).map(({ text, rows }) => {
    const names = rows.flatMap((at) => written[at]?.label ?? []).join(", ");
    return names ? `${names}: ${text}` : text;
  });
  const tests = written.filter(
    (test) => /^x$/i.test(test.unit.trim()) && test.threshold.value !== null,
  );
  let closest: { test: HeadroomTest; room: RelativeRoom } | undefined;
  for (const test of tests) {
    const room = relativeRoom(test);
    if (room && (!closest || compareRoom(room, closest.room) < 0)) closest = { test, room };
  }
  const maintenance = tests.filter(ordinaryMaintenance);
  const test =
    closest?.test ??
    (maintenance.length === 1 ? maintenance[0] : undefined) ??
    (tests.length === 1 ? tests[0] : undefined);
  return {
    entry: source.entry,
    line: test?.line ?? source.table.line,
    test,
    /** Whether the table writes any test the gauge could draw: an `x` unit with a threshold. */
    drawable: tests.length > 0,
    qualifiers,
    headroom: closest && headroomPercent(closest.room),
    gap: !test
      ? "No comparable covenant headroom was stated."
      : test.current.value === null
        ? test.current.text || "No tested current ratio was stated."
        : undefined,
  };
}

type Reading = ReturnType<typeof overviewCreditReading>;

const inMultiple = (reading: Reading) => /^x$/i.test(reading.unit ?? "");
const inMoney = (reading: Reading) => Boolean(moneyCode(reading.unit ?? ""));

function drawnValue(reading: Reading, allowed: boolean) {
  return !allowed || reading.latest?.figure == null
    ? null
    : displayNumber(reading.latest.figure, reading.unit);
}

/** A covenant figure as the gauge draws it, in x. */
const covenantText = (text: string | undefined) => displayNumber(text?.replace(/\s*x$/i, ""), "x");

/**
 * Every reading the credit gauges draw, with the text of each figure as drawn (null or undefined
 * where none is). The strip draws from this, and so does the comparison in `drawnFigures.ts`.
 */
export function overviewGauges(view: ReportView) {
  const gross = overviewCreditReading(view, "gross");
  const net = overviewCreditReading(view, "net");
  const cover = overviewCreditReading(view, "cover");
  const cash = overviewCreditReading(view, "cash");
  const undrawn = overviewCreditReading(view, "undrawn");
  const covenant = overviewCovenant(view);
  const pf = inMultiple(net) ? statedNetProForma(net.latest) : null;
  const { test } = covenant;
  const limit = test?.threshold.value ?? null;
  return {
    readings: { gross, net, cover, cash, undrawn },
    pf,
    values: {
      gross: drawnValue(gross, inMultiple(gross)),
      net: drawnValue(net, inMultiple(net)),
      pf: pf ? displayNumber(pf, "x") : null,
      cover: drawnValue(cover, inMultiple(cover)),
      covenant: test?.current.value == null ? null : covenantText(test.current.text),
      limit: limit === null ? null : covenantText(test?.threshold.text),
      cash: drawnValue(cash, inMoney(cash)),
      undrawn: drawnValue(undrawn, inMoney(undrawn)),
    },
    changes: {
      gross: inMultiple(gross) ? gross.change : undefined,
      net: inMultiple(net) ? net.change : undefined,
      cover: inMultiple(cover) ? cover.change : undefined,
      cash: inMoney(cash) ? cash.change : undefined,
      undrawn: inMoney(undrawn) ? undrawn.change : undefined,
    },
  };
}

export type UndrawnFigure = { row: GapReaderRow; label: string; line?: number };

/**
 * The credit gauge figures a module's handoff gave no figure for (G-5, §1.9.6 rule 3: counted on
 * the module's source icon and listed in Evidence > What's missing). One per figure, labelled as
 * the module page's tile is (Financial foundation: its reader, typed Coverage data first; Legal &
 * covenants: "Covenant test"), `<label>: <the reason>`, with one `dedupKey` however many pages ask.
 * Each figure's handoff line is kept beside its row, for Evidence only. A blocked handoff draws
 * none of them and its state says so.
 */
export function undrawnGaugeFigures(entry: OutputEntry): UndrawnFigure[] {
  const { module } = entry.output;
  if ((module !== "CP-1" && module !== "CP-4") || blocked(entry)) return [];
  const figure = (label: string, reason: string, line?: number): UndrawnFigure => ({
    label,
    line,
    row: {
      kind: "unfilled-slot",
      module,
      severity: null,
      reason: `${label}: ${reason}`,
      dedupKey: `${module}|unfilled-slot|gauge:${label}`,
    },
  });
  if (module === "CP-1")
    return foundationGaugeGaps(entry).map(({ label, reason, line }) => figure(label, reason, line));
  const view = { entries: [{ ...entry, selected: true }] } as unknown as ReportView;
  const covenant = overviewCovenant(view);
  return covenant.drawable || !covenant.gap
    ? []
    : [figure("Covenant test", covenant.gap, covenant.line)];
}

export const gaugeGapRows = (entry: OutputEntry): GapReaderRow[] =>
  undrawnGaugeFigures(entry).map(({ row }) => row);
