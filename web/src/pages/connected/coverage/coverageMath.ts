import { displayMinus } from "@/utils/displayNumber";

/**
 * A written figure as an exact decimal string: optional "-", digits, optional "." digits. No exponent.
 * `compare` and `abs` expect normalised values produced by `dec`, `stats` or `difference`.
 */
export type Dec = string;

/** The unit a market measure is written in: DM and spread in "bps", yield in "%". */
export type MeasureUnit = "bps" | "%";

/** A written figure, accepting one trailing "%" only for a percent measure; null for anything else. */
function readMeasure(text: string, unit: MeasureUnit): Dec | null {
  if (unit === "%" && text.endsWith("%")) return dec(text.slice(0, -1));
  return dec(text);
}

export type Stats = { count: number; min: Dec; q1: Dec; median: Dec; q3: Dec; max: Dec };

/** The service's PLAIN_AMOUNT pattern on ASCII digits; stricter, as a non-ASCII digit gives null (the figure is left out, never misread). */
const PLAIN_AMOUNT = /^-?\d[\d,]*(?:\.\d+)?$/;

/** A figure as an integer count of 10^-scale units. */
type Scaled = { n: bigint; scale: number };

function parse(text: string): Scaled {
  const negative = text.startsWith("-");
  const body = negative ? text.slice(1) : text;
  const [whole = "", fraction = ""] = body.split(".");
  const n = BigInt(whole + fraction);
  return { n: negative ? -n : n, scale: fraction.length };
}

function raise(x: Scaled, scale: number): bigint {
  return x.n * 10n ** BigInt(scale - x.scale);
}

function render(n: bigint, scale: number): Dec {
  const negative = n < 0n;
  const digits = (negative ? -n : n).toString().padStart(scale + 1, "0");
  const whole = digits.slice(0, digits.length - scale);
  const fraction = digits.slice(digits.length - scale).replace(/0+$/, "");
  const text = fraction ? `${whole}.${fraction}` : whole;
  return negative && n !== 0n ? `-${text}` : text;
}

function scaleOf(xs: readonly Scaled[]): number {
  return xs.reduce((m, x) => Math.max(m, x.scale), 0);
}

/** The service's PLAIN_AMOUNT after one leading "+" (R15-33), commas removed; null for anything else. */
export function dec(text: string): Dec | null {
  const plain = text.startsWith("+") && !text.startsWith("+-") ? text.slice(1) : text;
  if (!PLAIN_AMOUNT.test(plain)) return null;
  const x = parse(plain.replaceAll(",", ""));
  return render(x.n, x.scale);
}

function parseAll(values: readonly string[]): Scaled[] | null {
  const out: Scaled[] = [];
  for (const v of values) {
    const d = dec(v);
    if (d === null) return null;
    out.push(parse(d));
  }
  return out;
}

/** Magnitude of a normalised `Dec` (from `dec`, `stats` or `difference`). */
export function abs(value: Dec): Dec {
  return value.startsWith("-") ? value.slice(1) : value;
}

/** Order of two normalised `Dec` values (from `dec`, `stats` or `difference`). */
export function compare(a: Dec, b: Dec): -1 | 0 | 1 {
  const x = parse(a);
  const y = parse(b);
  const scale = scaleOf([x, y]);
  const l = raise(x, scale);
  const r = raise(y, scale);
  return l < r ? -1 : l > r ? 1 : 0;
}

/** a minus b; null if either is not a figure. */
export function difference(a: string, b: string): Dec | null {
  const xs = parseAll([a, b]);
  if (!xs) return null;
  const [x, y] = xs as [Scaled, Scaled];
  const scale = scaleOf(xs);
  return render(raise(x, scale) - raise(y, scale), scale);
}

/** Null for an empty list or any non-figure. */
export function sum(values: readonly string[]): Dec | null {
  const xs = parseAll(values);
  if (!xs || xs.length === 0) return null;
  const scale = scaleOf(xs);
  return render(
    xs.reduce((t, x) => t + raise(x, scale), 0n),
    scale,
  );
}

/** Median of integers already on one scale; two middle figures are halved by adding a decimal place. */
function medianOf(sorted: readonly bigint[], scale: number): Dec {
  const mid = sorted.length >> 1;
  if (sorted.length % 2 === 1) return render(sorted[mid] as bigint, scale);
  const total = (sorted[mid - 1] as bigint) + (sorted[mid] as bigint);
  return render(total * 5n, scale + 1);
}

/** Null under three figures or any non-figure. Quartiles leave the middle figure out of both halves when the count is odd. */
export function stats(values: readonly string[]): Stats | null {
  const xs = parseAll(values);
  if (!xs || xs.length < 3) return null;
  const scale = scaleOf(xs);
  const sorted = xs.map((x) => raise(x, scale)).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  const half = sorted.length >> 1;
  const odd = sorted.length % 2;
  return {
    count: sorted.length,
    min: render(sorted[0] as bigint, scale),
    q1: medianOf(sorted.slice(0, half), scale),
    median: medianOf(sorted, scale),
    q3: medianOf(sorted.slice(half + odd), scale),
    max: render(sorted[sorted.length - 1] as bigint, scale),
  };
}

/** <= q1: 0; <= median: 1; <= q3: 2; else 3. A value that is not a figure is a caller error and throws. */
export function band(value: string, of: Stats): 0 | 1 | 2 | 3 {
  const v = dec(value);
  if (v === null) throw new RangeError(`band needs a figure, got "${value}"`);
  if (compare(v, of.q1) <= 0) return 0;
  if (compare(v, of.median) <= 0) return 1;
  if (compare(v, of.q3) <= 0) return 2;
  return 3;
}

/** Round num/den (den > 0) to `places` decimals, half away from zero, and write it as a trimmed `Dec`. */
export function roundedRatio(num: bigint, den: bigint, places: number): Dec {
  const scaled = (num < 0n ? -num : num) * 10n ** BigInt(places);
  const magnitude = (2n * scaled + den) / (2n * den);
  return render(num < 0n ? -magnitude : magnitude, places);
}

/** The median of figures (two middle figures are averaged exactly); null for none or any non-figure. */
export function median(values: readonly string[]): Dec | null {
  const xs = parseAll(values);
  if (!xs || xs.length === 0) return null;
  const scale = scaleOf(xs);
  const sorted = xs.map((x) => raise(x, scale)).sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  return medianOf(sorted, scale);
}

export type FitPoint = { key: string; x: string; y: string };
type FitDistance = {
  key: string;
  /** Whole basis points, half away from zero. */
  distance: Dec;
  words: string;
  /** Only where a non-zero distance rounds to "0": the exact distance in bps as a reduced fraction. */
  exact?: string;
};
export type Fit = {
  count: number;
  /** Slope, intercept and R² to two places, half away from zero, from exact arithmetic. */
  slope: Dec;
  intercept: Dec;
  /**
   * The exact slope and intercept as reduced fractions ("9/10"; a whole number has no denominator; "0" for zero),
   * for drawing the line so its distances agree with `distances` (R15-30).
   */
  slopeExact: string;
  interceptExact: string;
  /** Null when every y is the same (R² is undefined, not one). */
  r2: Dec | null;
  /** Each point's distance from the line in whole basis points, in the order given. */
  distances: FitDistance[];
};

/**
 * "20bps below line", "90bps above line". A zero distance is "on the line" only when it is exactly zero:
 * `exact` (a fraction such as "-1/4") says a non-zero distance rounded to zero, worded "less than 1bps".
 */
export function lineWords(distance: Dec, exact?: string): string {
  const sign = compare(distance, "0");
  if (sign === 0) {
    if (exact === undefined) return "on the line";
    return `less than 1bps ${exact.startsWith("-") ? "below" : "above"} line`;
  }
  return `${abs(distance)}bps ${sign < 0 ? "below" : "above"} line`;
}

function gcd(a: bigint, b: bigint): bigint {
  return b === 0n ? a : gcd(b, a % b);
}

/** num/den (den > 0) as a reduced fraction text, or undefined when it is exactly zero. */
function fractionText(num: bigint, den: bigint): string | undefined {
  if (num === 0n) return undefined;
  const g = gcd(num < 0n ? -num : num, den);
  return `${(num / g).toString()}/${(den / g).toString()}`;
}

/** num/den (den > 0) as a reduced fraction text; "0" for zero and no denominator for a whole number. */
function exactText(num: bigint, den: bigint): string {
  const f = fractionText(num, den);
  if (f === undefined) return "0";
  return f.endsWith("/1") ? f.slice(0, -2) : f;
}

/**
 * A coefficient as drawn (A-2): its two-place text, except a non-zero value that rounds to zero is
 * "<0.01" (or "–<0.01" below zero), never "0". `exact` is the matching `slopeExact` / `interceptExact`.
 */
export function drawnCoefficient(rounded: Dec, exact: string): string {
  if (rounded !== "0" || exact === "0") return rounded;
  return exact.startsWith("-") ? "–<0.01" : "<0.01";
}

type FitUnit = "bps" | "percent";
/**
 * Least-squares line of y on x over five or more points, in exact integer arithmetic; rounding
 * happens once, at the end. `yUnit` says what y is written in: "bps" gives distances as they are,
 * "percent" gives them times 100 (as bps) and reads a y written with one trailing "%". Null under five
 * points, any non-figure, or every x equal.
 */
export function fitLine(points: readonly FitPoint[], yUnit: FitUnit, trace = false): Fit | null {
  if (points.length < 5) return null;
  const xs = parseAll(points.map((p) => p.x));
  const ys = parseAll(
    points.map((p) => (yUnit === "percent" && p.y.endsWith("%") ? p.y.slice(0, -1) : p.y)),
  );
  if (!xs || !ys) return null;
  const scale = Math.max(scaleOf(xs), scaleOf(ys));
  const X = xs.map((v) => raise(v, scale));
  const Y = ys.map((v) => raise(v, scale));
  const n = BigInt(points.length);
  const sum1 = (v: readonly bigint[]) => v.reduce((t, q) => t + q, 0n);
  const sx = sum1(X);
  const sy = sum1(Y);
  const sxx = sum1(X.map((q) => q * q));
  const syy = sum1(Y.map((q) => q * q));
  const sxy = sum1(X.map((q, i) => q * (Y[i] as bigint)));
  const b = n * sxx - sx * sx;
  if (b === 0n) return null;
  const a = n * sxy - sx * sy;
  const unit = 10n ** BigInt(scale);
  const varY = n * syy - sy * sy;
  const times = yUnit === "percent" ? 100n : 1n;
  const distances = points.map((p, i) => {
    const num = ((Y[i] as bigint) * n * b - a * (X[i] as bigint) * n - sy * b + a * sx) * times;
    const den = n * b * unit;
    const distance = roundedRatio(num, den, 0);
    const exact = trace || distance === "0" ? fractionText(num, den) : undefined;
    return {
      key: p.key,
      distance,
      words: lineWords(distance, exact),
      ...(exact === undefined ? {} : { exact }),
    };
  });
  return {
    count: points.length,
    slope: roundedRatio(a, b, 2),
    intercept: roundedRatio(sy * b - a * sx, n * b * unit, 2),
    slopeExact: exactText(a, b),
    interceptExact: exactText(sy * b - a * sx, n * b * unit),
    r2: varY === 0n ? null : roundedRatio(a * a, b * varY, 2),
    distances,
  };
}

export type MarketPoint = {
  key: string;
  seniority: string;
  /** The reply's `seniorityGroup` (R15-26); grouping and labels use it when present. */
  seniorityGroup?: string;
  /** Tenor bucket as sent, e.g. "3 to 5 years". */
  tenor: string;
  bucket: string;
  /** Null, "" or blank: no stated currency, so in no market group (3.10). */
  currency: string | null;
  measure: string;
  /** Written value; null or a non-figure leaves the instrument out (never zero). */
  value: string | null;
};
export type MarketGroup = {
  count: number;
  median: Dec;
  /** Exact distance from the median for each instrument in the group. */
  members: { key: string; value: Dec; distance: Dec }[];
};

/** True where a currency is stated: not null, not empty, not blank (3.10). */
export const statesCurrency = (currency: string | null): currency is string =>
  currency !== null && currency.trim() !== "";

/**
 * `unit` is the measure's written unit ("%" accepts one trailing percent sign on each value). Median and
 * distances stay in that unit; `marketTooltip` draws a percent distance times 100 as bps.
 *
 * The instruments sharing the target's seniority, tenor bucket, rating bucket, currency and measure
 * (the target included), each with its exact distance from the group median. Counts instruments, not
 * issuers. Null under three instruments with a figure.
 */
export function marketGroup(
  points: readonly MarketPoint[],
  target: Omit<MarketPoint, "key" | "value">,
  unit: MeasureUnit = "bps",
): MarketGroup | null {
  // 3.10: an instrument that states no currency is in no group, as a member or as the target.
  if (!statesCurrency(target.currency)) return null;
  const same = (p: MarketPoint) =>
    (p.seniorityGroup ?? p.seniority) === (target.seniorityGroup ?? target.seniority) &&
    p.tenor === target.tenor &&
    p.bucket === target.bucket &&
    p.currency === target.currency &&
    p.measure === target.measure;
  const members = points.flatMap((p) => {
    const value = p.value === null ? null : readMeasure(p.value, unit);
    return same(p) && value !== null ? [{ key: p.key, value }] : [];
  });
  if (members.length < 3) return null;
  const mid = median(members.map((m) => m.value));
  if (mid === null) return null;
  return {
    count: members.length,
    median: mid,
    members: members.map((m) => ({ ...m, distance: difference(m.value, mid) as Dec })),
  };
}

const TENOR_SHORT: Readonly<Record<string, string>> = {
  "under 3 years": "<3y",
  "3 to 5 years": "3–5y",
  "over 5 years": ">5y",
};

/**
 * `+62bps vs median of 7 (1L · 3–5y · B), computed`. `distance` is in the measure's unit; a percent
 * measure is times 100. Rounded half away from zero to whole bps; a non-zero distance that rounds to
 * nothing is `<1bps` (as `displayNumber` draws it), a true zero stays `0bps`. A negative distance uses the
 * minus `displayNumber` draws inline.
 */
export function marketTooltip(
  distance: Dec,
  count: number,
  seniority: string,
  tenor: string,
  bucket: string,
  unit: MeasureUnit = "bps",
  seniorityGroup?: string,
): string {
  const ratio = parse(distance);
  const times = unit === "%" ? 100n : 1n;
  const whole = roundedRatio(ratio.n * times, 10n ** BigInt(ratio.scale), 0);
  const sign = compare(distance, "0");
  const magnitude = whole === "0" && sign !== 0 ? "<1" : abs(whole);
  const shown =
    sign > 0 ? `+${magnitude}bps` : sign < 0 ? displayMinus(`${magnitude}bps`, "inline") : "0bps";
  const short = (Object.hasOwn(TENOR_SHORT, tenor) ? TENOR_SHORT[tenor] : undefined) ?? tenor;
  return `${shown} vs median of ${String(count)} (${seniorityGroup ?? seniority} · ${short} · ${bucket}), computed`;
}
