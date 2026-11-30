const DECIMAL = /^([+\-−–]?)(\d+|\d{1,3}(?:,\d{3})+)(?:\.(\d+))?$/;

/** An exact decimal, in units of 10^-places. Trailing places are retained. */
export function readDecimal(text: string) {
  const trimmed = text.trim();
  const accounting = /^\(([^()+\-−–]+)\)$/.exec(trimmed)?.[1];
  const match = DECIMAL.exec(accounting ?? trimmed);
  if (!match) return null;
  const [, sign, whole = "", fraction = ""] = match;
  const magnitude = BigInt(whole.replaceAll(",", "") + fraction);
  return {
    n: accounting !== undefined || (sign && sign !== "+") ? -magnitude : magnitude,
    places: fraction.length,
  };
}

export const decimalMagnitude = (n: bigint) => (n < 0n ? -n : n);
export const tenTo = (places: number) => 10n ** BigInt(places);

type Decimal = NonNullable<ReturnType<typeof readDecimal>>;
const atScale = ({ n, places }: Decimal, scale: number) => n * tenTo(scale - places);

export function compareDecimal(a: Decimal, b: Decimal): -1 | 0 | 1 {
  const places = Math.max(a.places, b.places);
  const [left, right] = [atScale(a, places), atScale(b, places)];
  return left < right ? -1 : left > right ? 1 : 0;
}

/** Positive rational rounded half-up; the caller applies the original sign. */
export function halfUp(numerator: bigint, denominator: bigint) {
  return (2n * numerator + denominator) / (2n * denominator);
}

/** Render a scaled integer without using floating point, including any trailing zeroes. */
export function decimalText(n: bigint, places: number, grouped = false) {
  const magnitude = decimalMagnitude(n);
  const digits = (places < 0 ? magnitude * tenTo(-places) : magnitude)
    .toString()
    .padStart(places + 1, "0");
  const split = digits.length - Math.max(0, places);
  const whole = digits.slice(0, split);
  const integer = grouped ? whole.replace(/\B(?=(\d{3})+$)/g, ",") : whole;
  return `${n < 0n ? "-" : ""}${integer}${places > 0 ? `.${digits.slice(split)}` : ""}`;
}

/** Legacy arithmetic accepts only a plain number and either form of the minus sign. */
export function readPlainDecimal(written: string) {
  const text = written.trim();
  return /^[-−]?\d/.test(text) ? readDecimal(text) : null;
}

/** `current - prior` in exact arithmetic, or null when either side is not a plain number. */
export function exactDifference(current: string, prior: string) {
  const a = readPlainDecimal(current);
  const b = readPlainDecimal(prior);
  if (!a || !b) return null;
  const places = Math.max(a.places, b.places);
  return decimalText(atScale(a, places) - atScale(b, places), places);
}
