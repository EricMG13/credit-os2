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
import { judge, ruleOfField, ruleOfKey } from "./directionRule";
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

function endpointSign(value: string | number | null | undefined) {
  if (typeof value === "number") return Number.isFinite(value) ? Math.sign(value) : null;
  return direction((value ?? "").trim().replace(/x$/iu, "").trim());
}

/** The keys `movedColour` judges: the approved table's measures that a mark is drawn for. */
const MOVED_KEYS = new Set([
  "leverage",
  "secured_leverage",
  "net_leverage",
  "coverage",
  "interestCover",
  "undrawn",
  "revenue",
  "adjusted_ebitda",
  "committed_resources",
  "covenant_headroom",
  "trigger_headroom",
]);
const MARK = {
  better: "text-better-mark",
  worse: "text-worse-mark",
  flat: "text-text-secondary",
  none: "text-text-secondary",
} as const;

/** Marks movement without judging measures absent from the approved direction table. */
export function movedColour(
  metric: string,
  change: string,
  current?: string | number | null,
  prior?: string | number | null,
) {
  const row = MOVED_KEYS.has(metric)
    ? ruleOfKey(metric)
    : Object.hasOwn(DIRECTION, metric)
      ? ruleOfField(metric)
      : undefined;
  const sign = direction(change);
  // A mark draws no unread endpoint: a multiple needs both figures it holds.
  const tone = row ? judge(row, sign, [endpointSign(current), endpointSign(prior)]) : "none";
  return {
    tone,
    mark: MARK[tone],
    direction: sign === 1 ? "up" : sign === -1 ? "down" : null,
  } as const;
}

/** Whether a change is better or worse for credit, by the owner's fixed table. */
export function tone(
  key: string,
  change: string | null,
  current?: string | number | null,
  prior?: string | number | null,
): "better" | "worse" | "flat" | "none" {
  const row = ruleOfKey(key);
  if (!row) return "none";
  // Without endpoints the two-argument form reads the fixed direction table alone.
  // Display callers pass the pair; the three multiples need both at or above zero.
  const alone = current === undefined && prior === undefined;
  return judge(
    row,
    change === null ? null : direction(change),
    alone ? "alone" : [endpointSign(current), endpointSign(prior)],
  );
}

export { direction as changeSign };
