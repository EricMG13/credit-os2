import {
  decimalMagnitude,
  decimalText,
  halfUp,
  readDecimal,
  readPlainDecimal,
  tenTo,
} from "@/utils/decimalText";
import {
  displayMinus,
  displayNumber,
  fractionUnit,
  type NumberContext,
} from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { DIRECTION } from "./coverage/direction";
import { withUnit } from "./moneyUnits";
import { changePeriodLabel } from "./report/leads/kit/changes";

export { exactDifference } from "@/utils/decimalText";

function direction(change: string) {
  const value = readPlainDecimal(change);
  return value ? (value.n > 0n ? 1 : value.n < 0n ? -1 : 0) : null;
}

type ChangeComparison = {
  priorPeriod?: string | null;
  currentPeriod?: string | null;
  priorValue?: string | number | null;
  context?: NumberContext;
};
type Decimal = NonNullable<ReturnType<typeof readDecimal>>;

/** Growth in tenths of a percent, from the exact amount and the stated positive base. */
function moneyGrowth(change: Decimal, { priorValue, context = "inline" }: ChangeComparison) {
  const base = priorValue == null ? null : readDecimal(String(priorValue));
  if (!base || base.n <= 0n) return null;
  const numerator = decimalMagnitude(change.n) * tenTo(base.places + 3);
  const tenths = halfUp(numerator, base.n * tenTo(change.places));
  if (tenths === 0n && numerator !== 0n)
    return change.n < 0n ? displayMinus("<0.1%", context) : "<0.1%";
  return displayNumber(decimalText(change.n < 0n ? -tenths : tenths, 1), "%", context);
}

function readerChange(change: Decimal, unit: string, comparison: ChangeComparison) {
  if (moneyCode(unit)) return moneyGrowth(change, comparison);
  const shift = fractionUnit(unit) ? 4 : /^(?:%|percent|percentage)$/i.test(unit) ? 2 : 0;
  return displayNumber(
    decimalText(change.n, change.places - shift),
    shift ? "bps" : unit,
    comparison.context,
  );
}

/** With a comparison use reader notation; without one preserve the legacy exact-value rendering. */
export function changeText(change: string, unit?: string | null): string;
export function changeText(
  change: string,
  unit: string | null | undefined,
  comparison: ChangeComparison,
): string | null;
export function changeText(change: string, unit?: string | null, comparison?: ChangeComparison) {
  if (!comparison) return `${direction(change) === 1 ? "+" : ""}${withUnit(change, unit)}`;
  if (!comparison.priorPeriod?.trim()) return null;
  const quoted = /^(.+?)\s*pp$/i.exec(change.trim())?.[1];
  if (quoted !== undefined && readDecimal(quoted)) return change;
  const value = readDecimal(change);
  if (!value) return null;
  const drawn = readerChange(value, unit?.trim() ?? "", comparison);
  return drawn === null
    ? null
    : `${value.n > 0n ? "+" : ""}${drawn} ${changePeriodLabel(comparison.priorPeriod, comparison.currentPeriod)}`;
}

const lowerIsBetter = new Set([
  "leverage",
  "net_leverage",
  "netDebt",
  "gross_debt",
  "net_debt",
  "added_interest",
]);
const higherIsBetter = new Set([
  "coverage",
  "interestCover",
  "revenue",
  "adjusted_ebitda",
  "ebitda_margin",
  "undrawn",
  "liquidity",
  "freeCashFlow",
  "free_cash_flow",
]);
const leverageKeys = new Set(["leverage", "net_leverage"]);
const coverageKeys = new Set(["coverage", "interestCover"]);

function endpointSign(value: string | number | null | undefined) {
  if (typeof value === "number") return Number.isFinite(value) ? Math.sign(value) : null;
  return direction((value ?? "").trim().replace(/x$/iu, "").trim());
}

const DIRECTION_ALIASES: Readonly<Record<string, keyof typeof DIRECTION>> = {
  leverage: "cp-1/leverage/total-debt-ebitda",
  net_leverage: "cp-1/leverage/net-debt-ebitda",
  coverage: "cp-1/interest-cover/ebitda-cash-interest",
  interestCover: "cp-1/interest-cover/ebitda-cash-interest",
  undrawn: "cp-1/liquidity/undrawn-committed-facilities",
  revenue: "cp-1/revenue-and-ebitda/revenue",
  adjusted_ebitda: "cp-1/revenue-and-ebitda/adjusted-ebitda",
  committed_resources: "cp-3c/refinancing-need/committed-resources",
};

const HEADROOM = new Set(["covenant_headroom", "trigger_headroom"]);
const MARK = {
  better: "text-better-mark",
  worse: "text-worse-mark",
  flat: "text-text-secondary",
  none: "text-text-secondary",
} as const;
type MovedTone = keyof typeof MARK;

/** Marks movement without judging measures absent from the approved direction table. */
export function movedColour(
  metric: string,
  change: string,
  current?: string | number | null,
  prior?: string | number | null,
) {
  const field = Object.hasOwn(DIRECTION_ALIASES, metric)
    ? (DIRECTION_ALIASES[metric] ?? metric)
    : metric;
  const better = HEADROOM.has(metric)
    ? "higher"
    : Object.hasOwn(DIRECTION, field)
      ? DIRECTION[field]
      : undefined;
  const sign = direction(change);
  let tone: MovedTone = "none";
  const positive =
    better !== "lower" || [current, prior].every((value) => endpointSign(value) === 1);
  if (better && positive && sign !== null) {
    if (sign === 0) tone = "flat";
    else tone = sign > 0 === (better === "higher") ? "better" : "worse";
  }
  return {
    tone,
    mark: MARK[tone],
    direction: sign === 1 ? "up" : sign === -1 ? "down" : null,
  } as const;
}

/** Whether a change is better or worse for credit, by the owner's fixed table. */
export function tone(
  key: string,
  change: string,
  current?: string | number | null,
  prior?: string | number | null,
): "better" | "worse" | "flat" | "none" {
  const known = lowerIsBetter.has(key) || higherIsBetter.has(key);
  const sign = direction(change);
  if (!known || sign === null) return "none";
  // Without endpoints the two-argument form reads the fixed direction table alone.
  // Display callers pass the pair. Leverage requires positive values, cover non-negative values.
  if (
    (current !== undefined || prior !== undefined) &&
    (leverageKeys.has(key) || coverageKeys.has(key))
  ) {
    const minimum = leverageKeys.has(key) ? 1 : 0;
    if ([current, prior].some((value) => (endpointSign(value) ?? -1) < minimum)) return "none";
  }
  if (sign === 0) return "flat";
  return sign > 0 === higherIsBetter.has(key) ? "better" : "worse";
}

export { direction as changeSign };
