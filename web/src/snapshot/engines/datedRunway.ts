import {
  compare,
  parseBigDecimal,
  quantizeHalfEven,
  runwayPeriod,
  toExactString,
  type BigDecimal,
} from "./bigDecimal";

type Amount = { amount: string };
export type DatedCapex = Amount & { date: string | null; unit: string };

export type DatedLiquidityInput = {
  currency: string;
  unit: string;
  openingCash: string;
  revolverAvailable: string | null;
  revolverRate: string;
  minimumCash: string;
  quarterlyFcf: (Amount & { date: string })[];
  maturities: (Amount & { date: string | null; label: string })[];
  datedCapex: DatedCapex[];
  undatedReceipts: (Amount & { label: string })[];
};

function decimal(value: string): BigDecimal {
  const parsed = parseBigDecimal(value);
  if (parsed === null) throw new RangeError("Invalid decimal in the liquidity schedule.");
  return parsed;
}

const fourPlaces = (value: BigDecimal) => toExactString(quantizeHalfEven(value, 4));
const maybeFourPlaces = (value: BigDecimal | null) => (value === null ? null : fourPlaces(value));

export function quantizeFourPlaces(value: string) {
  return fourPlaces(decimal(value));
}

export function isDatedLiquidityDay(date: string) {
  const parsed = new Date(`${date}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === date;
}

function datedOutflows(input: DatedLiquidityInput) {
  for (const capex of input.datedCapex) {
    if (!capex.unit.trim()) throw new RangeError("Dated capex requires a unit.");
    if (![input.unit, `${input.currency} ${input.unit}`].includes(capex.unit.trim())) {
      throw new RangeError("Dated capex must use the reporting unit.");
    }
  }
  return [...input.maturities, ...input.datedCapex].flatMap(({ date, amount }) =>
    date === null ? [] : [{ date, amount: decimal(amount) }],
  );
}

export function evaluateDatedLiquidity(input: DatedLiquidityInput) {
  const missingTiming = [...input.maturities, ...input.datedCapex].some(({ date }) => !date);
  const outflows = datedOutflows(input);
  const quarters = [...input.quarterlyFcf].sort((a, b) => a.date.localeCompare(b.date));
  const lastDate = quarters.at(-1)?.date;
  if (!lastDate || new Set(quarters.map(({ date }) => date)).size !== quarters.length) {
    throw new RangeError("The schedule requires distinct quarter-end dates.");
  }
  const available = input.revolverAvailable === null ? null : decimal(input.revolverAvailable);
  const facility = { available, minimumCash: decimal(input.minimumCash) };
  const annualRate = decimal(input.revolverRate);
  let balance = { cash: decimal(input.openingCash), drawn: { coef: 0n, exp: 0 } };
  let previousEndDate: string | null = null;
  const draws: ReturnType<typeof runwayPeriod>["events"] = [];

  const periods = (missingTiming ? [] : quarters).map(({ date, amount }) => {
    const period = runwayPeriod(balance, facility, {
      endDate: date,
      previousEndDate,
      fcf: decimal(amount),
      annualRate,
      outflows,
    });
    balance = { cash: period.cash, drawn: period.drawn };
    previousEndDate = date;
    draws.push(...period.events);
    return { periodEndDate: date, endingCash: fourPlaces(period.cash) };
  });
  const disclosures = [];
  if (missingTiming) disclosures.push("Timing is missing for a capex outflow or maturity.");
  if (available === null) disclosures.push("Revolver availability is missing.");
  if (!missingTiming && outflows.some(({ date }) => date > lastDate)) {
    disclosures.push("The FCF schedule ends before all dated outflows.");
  }
  const events = draws.map(({ date, cashBeforeDraw, requiredDraw, headroom, breachesMinimum }) => ({
    eventDate: date,
    cashBeforeDraw: fourPlaces(cashBeforeDraw),
    drawAmount: fourPlaces(requiredDraw),
    projectedAvailableLiquidity: maybeFourPlaces(headroom),
    shortfallAmount:
      breachesMinimum && headroom !== null
        ? fourPlaces({ ...headroom, coef: -headroom.coef })
        : null,
    breachesMinimum,
  }));
  const trough = (event: (typeof events)[number]) =>
    decimal(event.projectedAvailableLiquidity ?? event.cashBeforeDraw);
  const minimum = events.reduce<(typeof events)[number] | null>(
    (lowest, event) =>
      lowest === null || compare(trough(event), trough(lowest)) < 0 ? event : lowest,
    null,
  );
  return {
    currency: input.currency,
    unit: input.unit,
    timingStatus: missingTiming ? ("missing_timing" as const) : ("dated" as const),
    disclosures,
    revolverAvailabilityStatus: available === null ? ("missing" as const) : ("known" as const),
    periods,
    events,
    datedMinimum: minimum,
    firstBreachDate: events.find(({ breachesMinimum }) => breachesMinimum)?.eventDate ?? null,
    shortfallAmount: events.reduce<string | null>((largest, event) => {
      const amount = event.shortfallAmount;
      return amount !== null && (largest === null || compare(decimal(amount), decimal(largest)) > 0)
        ? amount
        : largest;
    }, null),
    undatedReceipts: input.undatedReceipts.map(({ label, amount }) => ({
      label,
      amount: quantizeFourPlaces(amount),
      date: null,
      dated: false as const,
    })),
  };
}
