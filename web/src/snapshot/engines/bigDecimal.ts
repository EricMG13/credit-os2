import { decimalMagnitude, decimalText, halfUp, tenTo as rawTenTo } from "../../utils/decimalText";

/** An exact value of coef × 10^exp. The exponent also retains written decimal places. */
export interface BigDecimal {
  readonly coef: bigint;
  readonly exp: number;
}

const ZERO: BigDecimal = { coef: 0n, exp: 0 };
const DECIMAL = /^([+-]?)(\d*)(?:\.(\d*))?(?:e([+-]?\d+))?$/i;
const MAX_SCALE_EXPONENT = 1000;

export function parseBigDecimal(written: number): BigDecimal;
export function parseBigDecimal(written: string | null | undefined): BigDecimal | null;
export function parseBigDecimal(written: number | string | null | undefined): BigDecimal | null {
  const parts = DECIMAL.exec(String(written).trim());
  if (parts !== null) {
    const [, sign = "", whole = "", fraction = "", power = "0"] = parts;
    const digits = whole + fraction;
    if (digits !== "") {
      const coef = BigInt(sign + digits);
      const exp = Number(power) - fraction.length;
      return coef === 0n && exp > 0 ? ZERO : { coef, exp: checkedExponent(exp) };
    }
  }
  if (typeof written === "number") throw new RangeError("The decimal must be finite.");
  return null;
}

function checkedExponent(exp: number): number {
  if (!Number.isSafeInteger(exp) || Math.abs(exp) > MAX_SCALE_EXPONENT) {
    throw new RangeError("The decimal exponent is out of range.");
  }
  return exp;
}

const tenTo = (n: number) => rawTenTo(checkedExponent(n));

const atExponent = (x: BigDecimal, exp: number) => x.coef * tenTo(checkedExponent(x.exp) - exp);

export function add(a: BigDecimal, b: BigDecimal): BigDecimal {
  const exp = Math.min(a.exp, b.exp);
  return { coef: atExponent(a, exp) + atExponent(b, exp), exp };
}

export function sub(a: BigDecimal, b: BigDecimal): BigDecimal {
  return add(a, { coef: -b.coef, exp: b.exp });
}

export function mul(a: BigDecimal, b: BigDecimal): BigDecimal {
  return { coef: a.coef * b.coef, exp: checkedExponent(a.exp + b.exp) };
}

function halfEven(numerator: bigint, denominator: bigint): bigint {
  const quotient = numerator / denominator;
  const twiceRemainder = 2n * (numerator % denominator);
  return twiceRemainder > denominator || (twiceRemainder === denominator && quotient % 2n !== 0n)
    ? quotient + 1n
    : quotient;
}

export function div38HalfEven(a: BigDecimal, b: BigDecimal): BigDecimal {
  if (b.coef === 0n) throw new RangeError("Cannot divide by zero.");
  const preferred = checkedExponent(a.exp - b.exp);
  if (a.coef === 0n) return { coef: 0n, exp: preferred };
  const top = decimalMagnitude(a.coef);
  const bottom = decimalMagnitude(b.coef);
  const order = top.toString().length - bottom.toString().length;
  const belowOrder = order < 0 ? top * tenTo(-order) < bottom : top < bottom * tenTo(order);
  const scale = 37 - order + (belowOrder ? 1 : 0);
  const numerator = top * tenTo(Math.max(0, scale));
  const denominator = bottom * tenTo(Math.max(0, -scale));
  let coef = halfEven(numerator, denominator);
  let exp = preferred - scale;
  if (numerator % denominator === 0n) {
    // Exact division keeps the preferred exponent where the denominator allows it.
    while (exp < preferred && coef % 10n === 0n) {
      coef /= 10n;
      exp += 1;
    }
  } else if (coef === tenTo(38)) {
    coef /= 10n;
    exp += 1;
  }
  return { coef: a.coef * b.coef < 0n ? -coef : coef, exp: checkedExponent(exp) };
}

export function quantizeHalfEven(x: BigDecimal, places: number): BigDecimal {
  const exp = checkedExponent(-places);
  if (x.exp >= exp) return { coef: atExponent(x, exp), exp };
  const rounded = halfEven(decimalMagnitude(x.coef), tenTo(exp - checkedExponent(x.exp)));
  return { coef: x.coef < 0n ? -rounded : rounded, exp };
}

export function compare(a: BigDecimal, b: BigDecimal): -1 | 0 | 1 {
  const { coef } = sub(a, b);
  return coef < 0n ? -1 : coef > 0n ? 1 : 0;
}

export const min = (a: BigDecimal, b: BigDecimal): BigDecimal => (compare(a, b) <= 0 ? a : b);
export const max = (a: BigDecimal, b: BigDecimal): BigDecimal => (compare(a, b) >= 0 ? a : b);
export function toExactString(x: BigDecimal): string {
  if (x.coef === 0n && x.exp >= 0) return "0";
  return decimalText(x.coef, -checkedExponent(x.exp));
}

/** Group the rounded magnitude so the caller can apply its display sign. */
export function groupedHalfUp(x: BigDecimal, places: number): string {
  const shift = checkedExponent(x.exp) + checkedExponent(places);
  const magnitude = decimalMagnitude(x.coef);
  const rounded = halfUp(magnitude * tenTo(Math.max(0, shift)), tenTo(Math.max(0, -shift)));
  return decimalText(rounded, places, true);
}

export function toNumber(x: BigDecimal): number {
  const value = Number(`${String(x.coef)}e${String(x.exp)}`);
  return value === 0 ? 0 : value;
}

type Balance = { cash: BigDecimal; drawn: BigDecimal };
type Facility = { available: BigDecimal | null; minimumCash: BigDecimal };

interface Quarter {
  endDate: string;
  previousEndDate: string | null;
  fcf: BigDecimal;
  annualRate: BigDecimal;
  outflows: readonly { date: string; amount: BigDecimal }[];
}

function day(date: string): number {
  const time = Date.parse(`${date}T00:00:00Z`);
  if (!Number.isFinite(time) || new Date(time).toISOString().slice(0, 10) !== date) {
    throw new RangeError(`Invalid runway date: ${date}`);
  }
  return time / 86_400_000;
}

function drawToMinimum(balance: Balance, facility: Facility, date: string | null) {
  const cashBeforeDraw = balance.cash;
  const requiredDraw = sub(facility.minimumCash, cashBeforeDraw);
  balance.drawn = add(balance.drawn, requiredDraw);
  balance.cash = facility.minimumCash;
  const headroom = facility.available === null ? null : sub(facility.available, balance.drawn);
  return {
    date,
    cashBeforeDraw,
    requiredDraw,
    headroom,
    breachesMinimum: headroom === null ? null : headroom.coef < 0n,
  };
}

/** The dated projection records required funding even beyond the commitment. With no quarter
 * schedule it answers the legacy model's immediate draw requirement at its closing cash. */
export function runwayPeriod(opening: Balance, facility: Facility, quarter?: Quarter) {
  const balance = { ...opening };
  const events: ReturnType<typeof drawToMinimum>[] = [];
  let interest = ZERO;
  if (quarter !== undefined) {
    const end = day(quarter.endDate);
    const previous = quarter.previousEndDate === null ? null : day(quarter.previousEndDate);
    if (previous !== null && previous >= end) throw new RangeError("Runway quarters must advance.");
    let balanceDays = mul(balance.drawn, parseBigDecimal(previous === null ? 0 : end - previous));
    const payments = new Map<string, BigDecimal>();
    for (const { date, amount } of quarter.outflows) {
      const due = day(date);
      if (due > end || (previous !== null && due <= previous)) continue;
      payments.set(date, add(payments.get(date) ?? ZERO, amount));
    }
    for (const [date, amount] of [...payments].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) {
      balance.cash = sub(balance.cash, amount);
      if (compare(balance.cash, facility.minimumCash) >= 0) continue;
      const event = drawToMinimum(balance, facility, date);
      events.push(event);
      balanceDays = add(balanceDays, mul(event.requiredDraw, parseBigDecimal(end - day(date))));
    }
    interest = div38HalfEven(mul(balanceDays, quarter.annualRate), { coef: 365n, exp: 0 });
    balance.cash = sub(add(balance.cash, quarter.fcf), interest);
  }
  if (compare(balance.cash, facility.minimumCash) < 0) {
    events.push(drawToMinimum(balance, facility, quarter?.endDate ?? null));
  }
  const sweep = min(balance.drawn, max(ZERO, sub(balance.cash, facility.minimumCash)));
  return { cash: sub(balance.cash, sweep), drawn: sub(balance.drawn, sweep), interest, events };
}
