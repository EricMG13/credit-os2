import { compareDecimal, decimalText, readDecimal } from "@/utils/decimalText";
import { blocked } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { changeText, exactDifference, tone } from "../../signal";
import { figureSource } from "./figureData";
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
  const signal = tone(direction, difference, latest.figure, prior.figure);
  return { text, direction: signal === "none" ? ("flat" as const) : signal };
}

/** In the legacy CP-1 leverage table the basis cell belongs to both leverage columns. */
export function statedNetProForma(point: Point | undefined) {
  if (
    !point?.basis ||
    point.figure === null ||
    !/\bnet (?:figure|leverage|debt)\b/i.test(point.basis)
  )
    return null;
  const stated = [
    ...point.basis.matchAll(/\bpro forma\s+(\d+(?:\.\d+)?)\s*(?:x\b|(?=[).;]|$))/giu),
  ];
  return stated.length === 1 ? (stated[0]?.[1] ?? null) : null;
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

/** Use the closest stated test by relative headroom, or the ordinary maintenance level when
 * current comparisons are absent. Conditional incurrence limits cannot stand in for it. */
export function overviewCovenant(view: ReportView) {
  const source = figureSource(view, "CP-4", "Covenant headroom", "Legal & covenants");
  if (source.state === "gap") return { entry: source.entry, gap: source.reason };
  const tests = (headroomTests(source.table, source.descriptor) ?? []).filter(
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
    numerator: closest && decimalText(closest.room.numerator.n, closest.room.numerator.places),
    denominator:
      closest && decimalText(closest.room.denominator.n, closest.room.denominator.places),
    gap: !test
      ? "No comparable covenant headroom was stated."
      : test.current.value === null
        ? test.current.text || "No tested current ratio was stated."
        : undefined,
  };
}
