import { readDecimal, tenTo } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { type OutputEntry } from "../../publishedReport";
import { tableUnder } from "./kit/tables";
import { axisAsOf, type LaneEvent } from "./read";

const MONEY = /\b(?:([Aa]pproximately)\s+)?([A-Z]{3})\s+([\d,.]+)\s+millions?\b/g;
const ACQUISITION = /\bacquisition\b/i;
const PAID_DIVIDEND = /\bdividend\b.*\bpaid\b/i;
const FINANCING = /\b(?:new (?:secured |unsecured )?financing|notes issued|drawn|new borrowing)\b/i;
const UNREALIZED =
  /\b(?:not (?:paid|acquired|issued|completed|drawn)|proposed|planned|cancell?ed|abandoned)\b/i;

type CapitalKind = "Acquisition" | "Dividend" | "Financing";

function amounts(text: string) {
  return [...text.matchAll(MONEY)].flatMap((match) => {
    const [, approximate, currency, figure] = match;
    const decimal = readDecimal(figure ?? "");
    if (!currency || !figure || !decimal) return [];
    const value = Number(figure.replaceAll(",", ""));
    if (!Number.isFinite(value)) return [];
    const display = `${approximate ? "≈" : ""}${displayNumber(figure, `${currency} millions`)}`;
    return [{ decimal, currency, value, display }];
  });
}

type Amount = ReturnType<typeof amounts>[number];

function classification(event: LaneEvent): { kind: CapitalKind; name: string } | null {
  const { event: text, status } = event;
  if (UNREALIZED.test(status) || UNREALIZED.test(text)) return null;
  if (ACQUISITION.test(text) && /\b(?:acquired|completed|acquisition)\b/i.test(status)) {
    const name = text.split(ACQUISITION)[0]?.trim();
    return { kind: "Acquisition", name: name || "Acquisition" };
  }
  if (PAID_DIVIDEND.test(text) || (/\bdividend\b/i.test(text) && /\bpaid\b/i.test(status)))
    return { kind: "Dividend", name: "Dividend paid" };
  if (FINANCING.test(text))
    return {
      kind: "Financing",
      name: /\bsecuriti[sz]ation\b/i.test(text) ? "Securitization draw" : "Financing",
    };
  return null;
}

function eventCapital(event: LaneEvent) {
  if (event.category !== "Historical" || event.precision !== "day" || event.from !== event.to)
    return null;
  const classed = classification(event);
  if (!classed) return null;
  const figures = amounts(event.event);
  const statedTotal = /\btotal\s*[.]*$/i.test(event.relevance.trim())
    ? amounts(event.relevance)
    : [];
  const [only, second] = figures;
  const [total] = statedTotal;
  const amount = !second
    ? only
    : classed.kind === "Dividend" &&
        statedTotal.length === 1 &&
        total &&
        equalsTotal(figures, total)
      ? total
      : undefined;
  return amount
    ? {
        ...classed,
        date: event.date,
        dateLabel: periodLabel(event.date),
        line: event.line,
        amount: amount.value,
        display: amount.display,
        reading: amount,
        time: event.from,
      }
    : null;
}

type CapitalEvent = NonNullable<ReturnType<typeof eventCapital>>;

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

/** Read a published aggregate only when it reconciles the same currency and recorded events. */
function acquisitionTotal(entry: OutputEntry, events: CapitalEvent[], year: string) {
  const table = tableUnder(entry, "Calculations");
  if (!table) return null;
  const operation = table.headers.indexOf("Operation");
  const period = table.headers.indexOf("Period / currency / quantity");
  const output = table.headers.indexOf("Output");
  const totals = table.rows.flatMap(({ line, cells }) => {
    const scope = cells[period] ?? "";
    if (
      cells[operation] !== "Sum" ||
      !scope.startsWith(`FY${year} `) ||
      !/\bacquisitions?\b/i.test(scope)
    )
      return [];
    const entries = amounts(cells[output] ?? "");
    const amount = entries.length === 1 ? entries[0] : undefined;
    return amount &&
      equalsTotal(
        events.map(({ reading }) => reading),
        amount,
      )
      ? [{ display: amount.display, line }]
      : [];
  });
  return totals.length === 1 ? (totals[0] ?? null) : null;
}

const KINDS = [
  { kind: "Acquisition", label: "Acquisitions" },
  { kind: "Dividend", label: "Paid distributions" },
  { kind: "Financing", label: "Financing" },
] as const;

export function businessCapital(
  entry: OutputEntry,
  events: readonly LaneEvent[],
  asOf: string | null,
) {
  const end = axisAsOf(asOf);
  if (!end) return null;
  const start = yearsBefore(end.time, 2);
  const latestYear = yearsBefore(end.time, 1);
  const historical = events.filter((event) => event.category === "Historical");
  const capital = historical.flatMap((event) => {
    const mark = eventCapital(event);
    return mark ? [mark] : [];
  });
  const recent = capital.filter(({ time }) => time >= start && time <= end.time);
  const afterCutoff = capital.filter(({ time }) => time > end.time);
  const earlier = historical.filter(({ to }) => to < start);
  const totals = KINDS.map(({ kind, label }) => {
    const qualifying = recent.filter((mark) => mark.kind === kind && mark.time > latestYear);
    const [single] = qualifying;
    const total =
      qualifying.length === 1 && single
        ? { display: single.display, line: single.line }
        : kind === "Acquisition"
          ? acquisitionTotal(entry, qualifying, end.text.slice(0, 4))
          : null;
    return { label, total };
  });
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
