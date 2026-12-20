import { periodLabel } from "@/utils/periodLabel";
import type { SourceTable } from "./visualData";

export const EVENT_HEADERS = [
  "Event date",
  "Date precision",
  "Published",
  "Event",
  "Status",
  "Source",
  "Credit relevance",
];

export const EVENT_LANES = ["Scheduled", "Historical", "Scenario", "User reminder"] as const;
const DAY = 86_400_000;

/** A day event is a point; one that only records a period keeps the period's width. */
export const isPeriod = (event: { from: number; to: number }) => event.to > event.from;
/** The end of the drawn extent: a period runs to the end of its last day. */
export const endOf = (event: { from: number; to: number }) =>
  isPeriod(event) ? event.to + DAY : event.from;

/** A day retains its day precision; dates and spans used for placement remain as recorded. */
export const eventDateLabel = (date: string) => periodLabel(date, { kind: "event" });

/**
 * The range the events cover, in display notation: the first event's date and
 * the date of the event that reaches furthest. Null when they read the same, so a lone event
 * prints no range. No computed or padded date is ever returned.
 */
export function recordedRange(events: { date: string; from: number; to: number }[]) {
  const first = events.reduce<(typeof events)[number] | null>(
    (best, event) => (!best || event.from < best.from ? event : best),
    null,
  );
  const last = events.reduce<(typeof events)[number] | null>(
    (best, event) =>
      !best ||
      endOf(event) > endOf(best) ||
      (endOf(event) === endOf(best) && event.from >= best.from)
        ? event
        : best,
    null,
  );
  return first && last && first.date !== last.date
    ? { first: eventDateLabel(first.date), last: eventDateLabel(last.date) }
    : null;
}

function dayOf(text: string) {
  const date = Date.parse(text);
  return Number.isFinite(date) && new Date(date).toISOString().slice(0, 10) === text ? date : null;
}

function periodParts(date: string, precision: string) {
  const patterns: Partial<Record<string, RegExp>> = {
    year: /^(\d{4})$/,
    quarter: /^(\d{4})-Q([1-4])$/,
    month: /^(\d{4})-(0[1-9]|1[0-2])$/,
  };
  const pattern = Object.hasOwn(patterns, precision) ? patterns[precision] : undefined;
  const match = pattern?.exec(date);
  if (!match) return null;
  const year = Number(match[1]);
  const part = Number(match[2]);
  const month = precision === "year" ? 1 : precision === "quarter" ? (part - 1) * 3 + 1 : part;
  const length = precision === "year" ? 12 : precision === "quarter" ? 3 : 1;
  return { year, month, length };
}

function dateSpan(date: string, precision: string) {
  if (precision === "day") {
    const from = /^\d{4}-\d{2}-\d{2}$/.test(date) ? dayOf(date) : null;
    return from === null ? null : { from, to: from };
  }
  const period = periodParts(date, precision);
  if (!period) return null;
  const from = dayOf(`${String(period.year)}-${String(period.month).padStart(2, "0")}-01`);
  if (from === null) return null;
  const end = new Date(from);
  end.setUTCFullYear(period.year, period.month - 1 + period.length, 1);
  return { from, to: end.getTime() - DAY };
}

/** One row's event, or what stops it being read, in words that finish "… is not drawn because". */
function eventRecord(
  [
    date = "",
    precision = "",
    published = "",
    event = "",
    status = "",
    source = "",
    relevance = "",
  ]: string[],
  index: number,
) {
  const category = EVENT_LANES.find((lane) => status === lane || status.startsWith(`${lane} — `));
  const span = dateSpan(date, precision);
  if (!span) return "an event’s date cannot be read at its stated precision";
  if (!category) return "an event’s status is not one this page can place";
  if (!event) return "an event in its table has no name";
  return { index, date, precision, published, event, status, source, relevance, category, ...span };
}

export function eventRecords(table: SourceTable) {
  if (table.headers.join("\0") !== EVENT_HEADERS.join("\0")) return [];
  return table.rows.flatMap((row, index) => {
    const record = eventRecord(row, index);
    return typeof record === "string" ? [] : [record];
  });
}

export function eventProblem(table: SourceTable) {
  if (table.headers.join("\0") !== EVENT_HEADERS.join("\0"))
    return "its table does not have the columns of an event list";
  const problem = table.rows.map(eventRecord).find((record) => typeof record === "string");
  return problem ?? "its table lists no event";
}

export type EventRecord = ReturnType<typeof eventRecords>[number];
