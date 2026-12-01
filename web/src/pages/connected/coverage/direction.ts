import type { Fact } from "../coverageData";
import { compare, dec, difference, type Dec } from "./coverageMath";

/** The ruled better/worse table (DESIGN.md, "Colour as signal"): exactly these fields, and no cash. */
export const DIRECTION: Readonly<Record<string, "lower" | "higher">> = {
  "cp-1/leverage/total-debt-ebitda": "lower",
  "cp-1/leverage/net-debt-ebitda": "lower",
  "cp-1/interest-cover/ebitda-cash-interest": "higher",
  "cp-1/liquidity/undrawn-committed-facilities": "higher",
  "cp-1/revenue-and-ebitda/revenue": "higher",
  "cp-1/revenue-and-ebitda/adjusted-ebitda": "higher",
  "cp-3c/refinancing-need/committed-resources": "higher",
};

/**
 * Typed fields (R15-13, DESIGN.md), keyed by the base name written in COVERAGE_FIELDS / R07_COVERAGE_FIELDS
 * (a written qualifier in parentheses is not part of the key). Cash and every field not listed have no direction.
 */
export const TYPED_DIRECTION: Readonly<Record<string, "lower" | "higher">> = {
  "net leverage": "lower",
  "gross leverage": "lower",
  "interest cover": "higher",
  "undrawn committed facilities": "higher",
  revenue: "higher",
  "EBITDA adjusted": "higher",
  "tightest test headroom": "higher",
  "notches to next trigger": "higher",
};

/** Null when the field has no ruled direction, or a "lower" field is negative at either end (a negative multiple). */
export function verdict(field: string, value: Dec, change: Dec): "better" | "worse" | "none" | null {
  const wanted = DIRECTION[field] ?? TYPED_DIRECTION[field];
  if (wanted === undefined) return null;
  const earlier = difference(value, change);
  if (wanted === "lower" && (earlier === null || compare(value, "0") < 0 || compare(earlier, "0") < 0)) return null;
  const sign = compare(change, "0");
  if (sign === 0) return "none";
  return (sign < 0) === (wanted === "lower") ? "better" : "worse";
}

const BELOW = new Set(["Passes below", "Passes at or below"]);
const ABOVE = new Set(["Passes above", "Passes at or above"]);

/**
 * Room against a limit, from the module's own Direction word: threshold minus current for the
 * "below" words, current minus threshold for the "above" words. Both facts must be figures with
 * the same stated unit, from the same run, output file and table row (`line`); a current that states a
 * different Direction than the threshold is not paired. Null otherwise.
 */
export function headroom(threshold: Fact, current: Fact): Dec | null {
  const word = threshold.direction;
  if (word === undefined || !(BELOW.has(word) || ABOVE.has(word))) return null;
  if (current.direction !== undefined && current.direction !== word) return null;
  if (threshold.run !== current.run || threshold.line !== current.line) return null;
  if (threshold.output !== current.output) return null;
  if (threshold.unit === undefined || threshold.unit !== current.unit) return null;
  if (threshold.at === null || current.at === null) return null;
  if (dec(threshold.text) === null || dec(current.text) === null) return null;
  return BELOW.has(word)
    ? difference(threshold.text, current.text)
    : difference(current.text, threshold.text);
}

export type Trend = {
  /** Calendar gap between the two period ends. */
  apart: "year" | "quarter";
  change: Dec;
  word: "better" | "worse" | "no change" | "up" | "down";
};

/** Whole calendar months from `earlier` to `current` (ISO dates, the day ignored); null if not dates. */
function monthsBetween(earlier: string, current: string): number | null {
  const m = /^(\d{4})-(\d{2})-\d{2}$/;
  const a = m.exec(earlier);
  const b = m.exec(current);
  if (!a || !b) return null;
  return (Number(b[1]) - Number(a[1])) * 12 + (Number(b[2]) - Number(a[2]));
}

/**
 * The difference between a figure and the same figure a year or a quarter earlier (period end dates
 * 12 or 3 calendar months apart; any other gap is null). The direction table decides better, worse
 * or no change; a field with no direction (or a negative multiple) reads up, down or no change.
 */
export function trend(
  field: string,
  current: { value: Dec; end: string },
  earlier: { value: Dec; end: string },
): Trend | null {
  const months = monthsBetween(earlier.end, current.end);
  const apart = months === 12 ? "year" : months === 3 ? "quarter" : null;
  if (apart === null) return null;
  const change = difference(current.value, earlier.value);
  if (change === null) return null;
  const judged = verdict(field, current.value, change);
  if (judged === "better" || judged === "worse") return { apart, change, word: judged };
  const sign = compare(change, "0");
  return { apart, change, word: sign === 0 ? "no change" : sign > 0 ? "up" : "down" };
}
