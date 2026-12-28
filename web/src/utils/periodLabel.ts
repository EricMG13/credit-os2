import { parsePeriod } from "./periodOrder";

export type PeriodNotation = {
  kind?: string | null;
  start?: string | null;
  end?: string | null;
  /** An ISO date or an MM-DD fiscal year end. Never assume a calendar fiscal year. */
  fiscalYearEnd?: string | null;
  /** Compare issuers whose otherwise identical labels end in different months. */
  showEndMonth?: boolean;
};

type End = NonNullable<NonNullable<ReturnType<typeof parsePeriod>>["end"]>;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const ISO_MONTH = /^\d{4}-\d{2}$/;
const ABBREVIATED_COUNT = [
  [/\bthree months\b/i, "3M"],
  [/\bsix months\b/i, "6M"],
  [/\bnine months\b/i, "9M"],
] as const;
const FISCAL_YEAR = /\bFY(?:E)?(?=\s*\d|\s+(?:to|ended|end)\b)/i;
const FORWARD = /^(?:Thereafter\s*\(\s*)?(FY\s*\d{2,4})\s+onward\s*\)?$/i;

const shortYear = (year: number) => String(year % 100).padStart(2, "0");
const monthOf = (month: number) => MONTHS[month - 1];

function monthLabel([year, month]: End) {
  return `${monthOf(month) ?? ""}-${shortYear(year)}`;
}

function dateOf(text: string | null | undefined) {
  if (!text || !DAY.test(text)) return null;
  return parsePeriod(text)?.end ?? null;
}

function fiscalEnd(written?: string | null) {
  return dateOf(written?.length === 5 ? `2000-${written}` : written);
}

/** Split only a written, valid date suffix; periods and keys continue to use the original cell. */
export function writtenPeriodName(written: string) {
  const [name, end, extra] = written.trim().split(/\s+\/\s+/);
  return !extra && name && dateOf(end) ? name : written.trim();
}

function datedLabel(end: End, kind: string, fiscalYearEnd?: string | null) {
  const [year, month, day] = end;
  if (kind === "event" || kind === "as-of")
    return `${String(day)} ${monthOf(month) ?? ""} ${String(year)}`;
  if (kind === "fy" || kind === "fiscal-year") return `FY${shortYear(year)}`;
  if (kind === "forecast" || kind === "forecast-year") return `FY${shortYear(year)}E`;
  if (kind === "quarter" || kind === "q") {
    const fye = fiscalEnd(fiscalYearEnd);
    if (fye) {
      const endMonth = fye[1];
      const back = (endMonth - month + 12) % 12;
      return `Q${String(4 - Math.floor(back / 3))}-${shortYear(year + (month > endMonth ? 1 : 0))}`;
    }
  }
  return monthLabel(end);
}

function prefix(text: string) {
  const re = /(?<![A-Z])(?:PF|PRO[ -]?FORMA|PRIOR[ -]+(?:LTM|TTM)|LTM|TTM|PYTD|YTD|NTM)(?![A-Z])/gi;
  const hit = text.replace(/['’(),.:\s]+/g, " ").match(re) ?? [];
  return hit
    .map((w) =>
      /^prior/i.test(w)
        ? "Prior LTM"
        : /^pro/i.test(w)
          ? "PF"
          : w.toUpperCase().replace(/^TTM$/, "LTM"),
    )
    .join(" ");
}

function labelBody(
  name: string,
  parsed: NonNullable<ReturnType<typeof parsePeriod>> & { end: End },
  notation: PeriodNotation,
) {
  const [year, month] = parsed.end;
  const yy = shortYear(year);
  const kind = notation.kind?.toLowerCase() ?? "";
  const annual = kind === "fy" || kind === "fiscal-year";
  const forecast =
    parsed.periodClass === "forecast" || kind === "forecast" || kind === "forecast-year";
  const suffix = /\d([EFBP])$/i.exec(name)?.[1]?.toUpperCase();
  const estimate = suffix ?? (forecast ? "E" : "");
  // An interim label keeps the same marker; `NTM` is drawn as its own prefix and needs none.
  const marker = suffix ?? (/\bNTM\b/i.test(name) ? "" : estimate);
  const count = /\b([369]M)(?![A-Z])/i.exec(name)?.[1]?.toUpperCase();
  if (count) return `${count}-${yy}${marker}`;
  if (parsed.span === "quarter") return `Q${String(month / 3)}-${yy}${marker}`;
  if (parsed.span === "half") return `H${String(month / 6)}-${yy}${marker}`;
  if (parsed.span === "date") {
    const dated = datedLabel(parsed.end, kind, notation.fiscalYearEnd);
    // An event or as-of date is drawn to the day: a marker glued to its year would misread.
    const bare = kind === "event" || kind === "as-of" || dated.endsWith("E");
    return bare ? dated : `${dated}${marker}`;
  }
  if (parsed.span === "month") return `${monthLabel(parsed.end)}${marker}`;
  if (/^CY\s*\d/i.test(name)) return `CY${yy}${estimate}`;
  if (FISCAL_YEAR.test(name) || annual || forecast) return `FY${yy}${estimate}`;
  return String(year);
}

function singleLabel(written: string, notation: PeriodNotation): string | null {
  const name = writtenPeriodName(written);
  const dated = ABBREVIATED_COUNT.reduce(
    (line, [words, short]) => line.replace(words, short),
    name,
  );
  const base = ISO_MONTH.test(dated) ? `${dated}-01` : dated;
  const parsed =
    parsePeriod(base) ??
    parsePeriod(base.replace(/(?<![A-Z])prior[\s()-]+(?=(?:ltm|ttm)(?![A-Z]))/i, " "));
  if (!parsed?.end) return null;
  // Only a real day, not an ISO month expanded for parsing, can draw with day precision.
  const options = ISO_MONTH.test(dated) ? { ...notation, kind: undefined } : notation;
  const body = labelBody(dated, { ...parsed, end: parsed.end }, options);
  const hint = prefix(dated);
  const end = dateOf(notation.end ?? written.trim().split(/\s+\/\s+/)[1]);
  const month = end ? monthLabel(end) : null;
  // A body that already names that month (`Sep-24`, `Sep-24E`) is not qualified with it again.
  const qualifier =
    notation.showEndMonth && month && month !== body.replace(/[EFBP]$/, "") ? ` · ${month}` : "";
  return `${hint ? `${hint} ` : ""}${body}${qualifier}`;
}

function rangeLabel(written: string, notation: PeriodNotation) {
  const explicit = written.split(/\s*→\s*|\s*–\s*|\s+to\s+/i);
  const isForecast = notation.kind === "forecast-span";
  const [first, last] = explicit;
  if (explicit.length !== 2 || !first || !last)
    return isForecast ? datedForecastSpan(notation) : null;
  if (isForecast && DAY.test(first) && DAY.test(last))
    return datedForecastSpan({ ...notation, start: first, end: last });
  const options = isForecast ? { kind: "forecast" } : {};
  const a = singleLabel(first, options);
  const b = singleLabel(last, options);
  if (!a || !b) return null;
  const separator = /E$/.test(a) && /E$/.test(b) ? "–" : " → ";
  return `${a}${separator}${b}`;
}

/** A date-only span needs a fiscal year end before dates can be named as fiscal years. */
function datedForecastSpan({ start, end, fiscalYearEnd }: PeriodNotation) {
  const first = dateOf(start);
  const last = dateOf(end);
  const fye = fiscalEnd(fiscalYearEnd);
  if (!first || !last || !fye || !start || !end || start > end) return null;
  const fiscalYear = ([year, month, day]: End) =>
    year + (month > fye[1] || (month === fye[1] && day > fye[2]) ? 1 : 0);
  return `FY${shortYear(fiscalYear(first))}E–FY${shortYear(fiscalYear(last))}E`;
}

/** Compact the display label, never the written key. With insufficient information, keep the text. */
export function periodLabel(written: string, notation: PeriodNotation = {}): string {
  const onward = FORWARD.exec(written.trim())?.[1];
  const maturity = onward && singleLabel(onward, {});
  return maturity
    ? `${maturity}+`
    : (rangeLabel(written, notation) ?? singleLabel(written, notation) ?? written);
}
