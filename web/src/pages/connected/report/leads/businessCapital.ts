import { decimalText, readDecimal, tenTo } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { type OutputEntry } from "../../publishedReport";
import { tableUnder } from "./kit/tables";
import { axisAsOf, type LaneEvent, type UnplacedEvent } from "./read";

const MONEY =
  /\b(?:([Aa]pproximately)\s+)?(USD|US\$|[A-Z]{3})\s*([\d,.]+)\s*([Bb]illions?|[Bb][Nn]|[Mm]illions?|[Mm])\b/g;
const ACQUISITION = /\bacquisitions?\b|\bbuyout\b/i;
const DISTRIBUTION =
  /\b(?:dividends?|shareholder returns?|capital returns?|distributions?|share buy-?backs?|buy-?backs?|share repurchases?|repurchases?)\b/i;
const PAID_WORD = /\b(?:paid|completed|repurchased|returned|distributed|settled)\b/i;
const UNPAID_DECLARED = /\b(?:declared|authorized|announced|pending)\b/i;
const NEW_MONEY =
  /\b(?:new (?:[\w-]+\s+){0,3}(?:financing|debt|borrowing|notes?|bonds?|term loans?|loans?|credit facilit(?:y|ies))|(?:notes?|bonds?|debentures?|debt|term loans?|loans?)\s+(?:issued|raised|incurred|borrowed)|debt issuance)\b/i;
const FINANCING = new RegExp(`${NEW_MONEY.source}|\\bdrawn\\b`, "i");
// Money paid back. "to repay" or "to redeem" states a use of new money, so it is not matched.
const REPAYMENT =
  /\b(?:repaid|prepaid|redeemed|repays|prepays|redeems|repayments?|prepayments?|redemptions?|paid down|pay-?down)\b/i;
const UNREALIZED =
  /\b(?:not (?:paid|acquired|issued|completed|closed|drawn)|proposed|planned|cancell?ed|abandoned|terminated)\b/i;
const PROSPECTIVE_STATUS = /\b(?:announced|pending|signed|agreement|declared|authorized)\b/i;

type CapitalKind = "Acquisition" | "Dividend" | "Financing";

function amounts(text: string) {
  return [...text.matchAll(MONEY)].flatMap((match) => {
    const [, approximate, rawCurrency, figure, unitWord] = match;
    const currency = rawCurrency?.toUpperCase() === "US$" ? "USD" : rawCurrency?.toUpperCase();
    const rawDecimal = readDecimal(figure ?? "");
    if (!currency || !figure || !rawDecimal) return [];
    const scale = /^(?:billions?|bn)$/i.test(unitWord ?? "") ? 3 : 0;
    const scaledText =
      scale > 0
        ? decimalText(rawDecimal.n, rawDecimal.places - scale, false)
        : decimalText(rawDecimal.n, rawDecimal.places, false);
    const decimal = readDecimal(scaledText);
    const value = Number(scaledText);
    if (!decimal || !Number.isFinite(value)) return [];
    // A billions amount keeps its written unit: the money-unit notation is millions only.
    const shown =
      scale > 0
        ? match[0].replace(/^approximately\s+/i, "")
        : displayNumber(scaledText, `${currency} millions`);
    const display = `${approximate ? "≈" : ""}${shown}`;
    return [{ decimal, currency, value, display }];
  });
}

type Amount = ReturnType<typeof amounts>[number];

/**
 * Whether a financing phrase states new money. "unclear" where the same words also state a
 * repayment and the page cannot tell the two apart: the event is then in no total.
 */
function newMoney(text: string, status: string): "yes" | "no" | "unclear" {
  const financing = FINANCING.exec(text);
  const statusIssued =
    /\b(?:issued|raised|incurred|borrowed|drawn)\b/i.test(status) &&
    /\b(?:notes?|bonds?|debentures?|debt|term loans?|loans?|credit facilit(?:y|ies)|revolver)\b/i.test(
      text,
    );
  if (!financing && !statusIssued) return "no";
  const repaid = REPAYMENT.exec(text);
  const stated = NEW_MONEY.test(text) || statusIssued;
  if (REPAYMENT.test(status) || (repaid && (!financing || repaid.index < financing.index)))
    return stated ? "unclear" : "no";
  return repaid && !stated ? "unclear" : "yes";
}

type Classed = { kind: CapitalKind; name: string; unclear?: true };

function distributionName(text: string) {
  if (/\bshareholder returns?\b/i.test(text)) return "Shareholder returns";
  if (/\b(?:buy-?backs?|repurchases?)\b/i.test(text)) return "Share buyback";
  return "Dividend paid";
}

function classification(event: LaneEvent): Classed | null {
  const { event: text, status } = event;
  if (UNREALIZED.test(status) || UNREALIZED.test(text)) return null;
  if (
    ACQUISITION.test(text) &&
    (/\b(?:acquired|completed|closed|settled|consummated|paid|acquisition)\b/i.test(status) ||
      (/^\s*historical\s*$/i.test(status) && !PROSPECTIVE_STATUS.test(text)))
  ) {
    const name = text.split(ACQUISITION)[0]?.trim();
    return { kind: "Acquisition", name: name || "Acquisition" };
  }
  if (
    DISTRIBUTION.test(text) &&
    (PAID_WORD.test(status) ||
      (PAID_WORD.test(text) && !UNPAID_DECLARED.test(status)) ||
      (/\b(?:buy-?backs?|repurchases?|shareholder returns?|capital returns?)\b/i.test(text) &&
        !UNPAID_DECLARED.test(status) &&
        !REPAYMENT.test(status)))
  )
    return { kind: "Dividend", name: distributionName(text) };
  const financing = newMoney(text, status);
  if (financing === "no") return null;
  return {
    kind: "Financing",
    name: /\bsecuriti[sz]ation\b/i.test(text) ? "Securitization draw" : "Financing",
    ...(financing === "unclear" && { unclear: true }),
  };
}

/** The one amount an event states, or none where it states none or several that do not reconcile. */
function statedAmount(event: LaneEvent, kind: CapitalKind) {
  const figures = amounts(event.event);
  const statedTotal = /\btotal\s*[.]*$/i.test(event.relevance.trim())
    ? amounts(event.relevance)
    : [];
  const [only, second] = figures;
  const [total] = statedTotal;
  if (!second) return only;
  return kind === "Dividend" && statedTotal.length === 1 && total && equalsTotal(figures, total)
    ? total
    : undefined;
}

/** A historical capital event, dated to any precision, with its amount where one can be read. */
function readEvent(event: LaneEvent) {
  const classed = event.category === "Historical" ? classification(event) : null;
  if (!classed) return null;
  const amount = classed.unclear ? undefined : statedAmount(event, classed.kind);
  return { ...classed, event, amount };
}

type CapitalReading = NonNullable<ReturnType<typeof readEvent>>;

/** A timeline mark: only an event dated to one day has a place on the axis. */
function eventCapital({ event, kind, name, amount }: CapitalReading) {
  if (!amount || event.precision !== "day" || event.from !== event.to) return null;
  return {
    kind,
    name,
    date: event.date,
    dateLabel: periodLabel(event.date),
    line: event.line,
    amount: amount.value,
    display: amount.display,
    reading: amount,
    time: event.from,
  };
}

function yearsBefore(timestamp: number, years: number) {
  const date = new Date(timestamp);
  const year = date.getUTCFullYear() - years;
  const month = date.getUTCMonth();
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return Date.UTC(year, month, Math.min(last, date.getUTCDate()));
}

function equalsTotal(events: readonly Amount[], total: Amount) {
  if (!events.length || events.some(({ currency }) => currency !== total.currency)) return false;
  const digits = Math.max(total.decimal.places, ...events.map(({ decimal }) => decimal.places));
  const sum = events.reduce(
    (value, { decimal }) => value + decimal.n * tenTo(digits - decimal.places),
    0n,
  );
  return sum === total.decimal.n * tenTo(digits - total.decimal.places);
}

const SCOPE_KIND: Record<CapitalKind, RegExp> = {
  Acquisition: /\bacquisitions?\b/i,
  Dividend: /\b(?:dividends?|distributions?|shareholder returns?|buy-?backs?|repurchases?)\b/i,
  Financing: /\b(?:financing|new debt|borrowings?|issuance)\b/i,
};

/** Read a published aggregate only when it reconciles the same currency and recorded events. */
function publishedTotal(
  entry: OutputEntry,
  kind: CapitalKind,
  events: readonly Amount[],
  year: string,
) {
  const table = tableUnder(entry, "Calculations");
  if (!table || !events.length) return null;
  const operation = table.headers.indexOf("Operation");
  const period = table.headers.indexOf("Period / currency / quantity");
  const output = table.headers.indexOf("Output");
  const yearPattern = new RegExp(`\\b(?:FY|LTM\\s+)?${year}\\b`, "i");
  const totals = table.rows.flatMap(({ line, cells }) => {
    const scope = cells[period] ?? "";
    const inPeriod = yearPattern.test(scope);
    if (
      !inPeriod &&
      (cells[operation] !== "Sum" ||
        !scope.startsWith(`FY${year} `) ||
        !SCOPE_KIND[kind].test(scope))
    )
      return [];
    if (cells[operation] !== "Sum" || !SCOPE_KIND[kind].test(scope)) return [];
    const entries = amounts(cells[output] ?? "");
    const amount = entries.length === 1 ? entries[0] : undefined;
    return amount && equalsTotal(events, amount) ? [{ display: amount.display, line }] : [];
  });
  return totals.length === 1 ? (totals[0] ?? null) : null;
}

const KINDS = [
  { kind: "Acquisition", label: "Acquisitions" },
  { kind: "Dividend", label: "Paid distributions" },
  { kind: "Financing", label: "Financing" },
] as const;

/**
 * A row the page could not place by date may fall in any period. Its status is not read, so any
 * row whose words name the kind counts.
 */
function mayBe(kind: CapitalKind, { event: text }: UnplacedEvent) {
  if (UNREALIZED.test(text)) return false;
  if (kind === "Acquisition") return ACQUISITION.test(text);
  if (kind === "Dividend") return DISTRIBUTION.test(text);
  return newMoney(text, "") !== "no";
}

/**
 * The twelve months' total of one kind. Every event that is in, or may be in, the twelve months
 * must be in it: one dated too coarsely to say, undated or without a readable amount leaves the
 * total a stated gap. No day is ever supplied for a coarser date.
 */
function twelveMonths(
  entry: OutputEntry,
  kind: CapitalKind,
  readings: readonly CapitalReading[],
  unplaced: readonly UnplacedEvent[],
  after: number,
  end: { time: number; text: string },
) {
  const possible = readings.filter(
    (item) => item.kind === kind && item.event.to > after && item.event.from <= end.time,
  );
  const counted = possible.flatMap(({ event, amount }) =>
    amount && event.from > after && event.to <= end.time ? [{ amount, line: event.line }] : [],
  );
  if (counted.length < possible.length || unplaced.some((row) => mayBe(kind, row)))
    return { total: null, incomplete: true };
  const [single] = counted;
  if (counted.length === 1 && single)
    return { total: { display: single.amount.display, line: single.line }, incomplete: false };
  const total =
    counted.length > 1
      ? publishedTotal(
          entry,
          kind,
          counted.map(({ amount }) => amount),
          end.text.slice(0, 4),
        )
      : null;
  return { total, incomplete: false };
}

export function businessCapital(
  entry: OutputEntry,
  events: readonly LaneEvent[],
  asOf: string | null,
  unplaced: readonly UnplacedEvent[] = [],
) {
  const end = axisAsOf(asOf);
  if (!end) return null;
  const start = yearsBefore(end.time, 2);
  const latestYear = yearsBefore(end.time, 1);
  const historical = events.filter((event) => event.category === "Historical");
  const readings = historical.flatMap((event) => {
    const reading = readEvent(event);
    return reading ? [reading] : [];
  });
  const capital = readings.flatMap((reading) => {
    const mark = eventCapital(reading);
    return mark ? [mark] : [];
  });
  const recent = capital.filter(({ time }) => time >= start && time <= end.time);
  const afterCutoff = capital.filter(({ time }) => time > end.time);
  const earlier = historical.filter(({ to }) => to < start);
  const totals = KINDS.map(({ kind, label }) => ({
    label,
    ...twelveMonths(entry, kind, readings, unplaced, latestYear, end),
  }));
  const date = new Date(start).toISOString().slice(0, 10);
  return {
    start: { date, label: periodLabel(date) },
    end: { date: end.text, label: periodLabel(end.text) },
    recent,
    afterCutoff,
    earlier,
    totals,
  };
}
