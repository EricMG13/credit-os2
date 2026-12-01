import type { Fact } from "../coverageData";
import { changePeriodLabel } from "../report/leads/kit/changes";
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

/** The slug `react_frontend/coverage_typed.field_id` writes for a name: casefold, runs of non-[a-z0-9] to "-", trimmed. */
const slug = (name: string): string => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

/** A typed field's reply id is `<module>/coverage-data/<slug of base>`; its base name, or the field as given. */
function baseName(field: string): string {
  const parts = field.split("/");
  if (parts.length !== 3 || parts[1] !== "coverage-data") return field;
  return Object.keys(TYPED_DIRECTION).find((base) => slug(base) === parts[2]) ?? field;
}

/** Null when the field has no ruled direction, or a "lower" field is negative at either end (a negative multiple). */
export function verdict(id: string, value: Dec, change: Dec): "better" | "worse" | "none" | null {
  const field = baseName(id);
  const wanted = Object.hasOwn(DIRECTION, field)
    ? DIRECTION[field]
    : Object.hasOwn(TYPED_DIRECTION, field)
      ? TYPED_DIRECTION[field]
      : undefined;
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
  /** Whether the two written period labels are a year or a quarter apart. */
  apart: "year" | "quarter";
  change: Dec;
  word: "better" | "worse" | "no change" | "up" | "down";
};

/**
 * The difference between a figure and the same figure a year or a quarter earlier, decided from the
 * WRITTEN period labels by the report's `changePeriodLabel` ("YoY" a year, "QoQ" a quarter; anything
 * else, such as FY2024 against an LTM, is null). The direction table decides better, worse or no
 * change; a field with no direction (or a negative multiple) reads up, down or no change.
 */
export function trend(
  field: string,
  current: { value: Dec; period: string },
  earlier: { value: Dec; period: string },
): Trend | null {
  const label = changePeriodLabel(earlier.period, current.period);
  const apart = label === "YoY" ? "year" : label === "QoQ" ? "quarter" : null;
  if (apart === null) return null;
  const change = difference(current.value, earlier.value);
  if (change === null) return null;
  const judged = verdict(field, current.value, change);
  if (judged === "better" || judged === "worse") return { apart, change, word: judged };
  const sign = compare(change, "0");
  return { apart, change, word: sign === 0 ? "no change" : sign > 0 ? "up" : "down" };
}
