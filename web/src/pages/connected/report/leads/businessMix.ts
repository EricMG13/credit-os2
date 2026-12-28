import { compareDecimal, readDecimal, tenTo } from "@/utils/decimalText";
import { parsePeriod } from "@/utils/periodOrder";
import { type OutputEntry, type Row, type Table } from "../../publishedReport";
import { changeText, exactDifference } from "../../signal";
import { columnOf, latestReportedItem } from "./kit/tables";
import { yearApart } from "./kit/changes";
import { readerCell } from "./read";

const FULL_MONEY = /^(?:(approximately)\s+)?([A-Z]{3})\s+([\d,.]+)\s+millions?$/i;
const WHOLE = /^(?:consolidated(?: revenue)?|total(?: revenue)?)$/i;
const OVERLAP =
  /\b(?:overlapping|not additive|non-additive|not mutually exclusive|double.count|overlap with)\b/i;
const END_MARKETS = /\b(?:end market|commercial|aftermarket|OEM|defen[cs]e|non-aerospace)\b/i;

export function businessMixTable(entry: OutputEntry) {
  const tables = entry.sections
    .filter((section) => /^revenue_business_mix\b/i.test(section.heading.trim()))
    .flatMap(({ blocks }) => blocks)
    .filter((block): block is Table => block.type === "table");
  return tables.length === 1 ? tables[0] : undefined;
}

function money(text: string) {
  const [, approximate, currency, figure] = FULL_MONEY.exec(text.trim()) ?? [];
  const decimal = figure ? readDecimal(figure) : null;
  if (!currency || !figure || !decimal) return null;
  const value = Number(figure.replaceAll(",", ""));
  return Number.isFinite(value)
    ? {
        currency: currency.toUpperCase(),
        figure,
        value,
        decimal,
        approximate: Boolean(approximate),
      }
    : null;
}

type Money = NonNullable<ReturnType<typeof money>>;
type MixRow = {
  label: string;
  period: string;
  prior: string;
  value: string;
  qualification: string;
  line: number;
};

function mixRows(table: Table): MixRow[] {
  const [label, value, period, qualification] = [
    "Business line",
    "Revenue mix",
    "Period",
    "Limitation",
  ].map((name) => columnOf(table, name));
  if (
    label === undefined ||
    value === undefined ||
    period === undefined ||
    label < 0 ||
    value < 0 ||
    period < 0
  )
    return [];
  return table.rows.map((row: Row) => {
    const [current = "", prior = ""] = (row.cells[period] ?? "")
      .split(";")
      .map((cell) => cell.trim());
    return {
      label: readerCell(row.cells[label] ?? ""),
      period: current,
      prior,
      value: row.cells[value] ?? "",
      qualification: row.cells[qualification ?? -1] ?? "",
      line: row.line,
    };
  });
}

function currentAmounts(rows: MixRow[]) {
  return rows.flatMap((row) => {
    const [now = "", prior = "", ...extra] = row.value.split(";");
    if (extra.length) return [];
    const amount = money(now);
    if (!amount || !row.label || row.label.includes("/") || OVERLAP.test(row.qualification))
      return [];
    return [{ ...row, amount, comparison: money(prior.trim().replace(/^prior\s+/i, "")) }];
  });
}

type Amount = ReturnType<typeof currentAmounts>[number];
const fiscalYear = (period: string) => {
  const parsed = parsePeriod(period);
  return (
    parsed?.periodClass === "actual" &&
    (parsed.span === "year" || (parsed.span === "date" && /^FY\s*\d{2,4}\s*\//i.test(period)))
  );
};

function amountsMatch(parts: Amount[], total: Money) {
  if (!parts.length || !parts.every((part) => part.amount.currency === total.currency))
    return false;
  const values = parts.map(({ amount }) => amount.decimal);
  const places = Math.max(total.decimal.places, ...values.map((value) => value.places));
  const sum = values.reduce((acc, value) => acc + value.n * tenTo(places - value.places), 0n);
  return compareDecimal({ n: sum, places }, total.decimal) === 0;
}

function matchingYears(prior: string, current: string) {
  const [before = "", previousEnd] = prior.split(/\s+\/\s+/);
  const [after = "", currentEnd] = current.split(/\s+\/\s+/);
  if (!yearApart(before, after)) return false;
  if (previousEnd === undefined && currentEnd === undefined) return true;
  const date = (end: string | undefined) => end && parsePeriod(end)?.end;
  const previous = date(previousEnd);
  const latest = date(currentEnd);
  return Boolean(
    previous &&
    latest &&
    latest[0] - previous[0] === 1 &&
    latest[1] === previous[1] &&
    latest[2] === previous[2],
  );
}

export function revenueMovement(row: Amount) {
  if (
    !row.comparison ||
    row.amount.currency !== row.comparison.currency ||
    row.comparison.value <= 0
  )
    return null;
  if (!matchingYears(row.prior, row.period)) return null;
  const difference = exactDifference(row.amount.figure, row.comparison.figure);
  if (difference === null) return null;
  const text = changeText(difference, `${row.amount.currency} millions`, {
    priorPeriod: row.prior,
    currentPeriod: row.period,
    priorValue: row.comparison.figure,
  });
  // Subtract the written amounts before converting for the plotted position.
  const growth = (Number(difference) / row.comparison.value) * 100;
  const approximate = row.amount.approximate || row.comparison.approximate;
  return text && Number.isFinite(growth)
    ? { text: approximate ? `≈${text}` : text, growth, difference, approximate }
    : null;
}

/** A legacy split must be a stated end-market partition with matching labels and an additive whole. */
function endMarkets(row: MixRow) {
  if (!END_MARKETS.test(row.label) || OVERLAP.test(row.qualification)) return null;
  const names = row.label.split("/").map((label) => label.trim());
  const values = row.value
    .trim()
    .replace(/^approximately\s+/i, "")
    .split("/")
    .map((label) => label.trim());
  if (
    names.length < 2 ||
    names.length !== values.length ||
    new Set(names).size !== names.length ||
    names.some((name) => !name)
  )
    return null;
  if (values.some((value) => !/^\d+(?:\.\d+)?%$/.test(value))) return null;
  const parts = names.map((name, at) => ({ name, figure: values[at]?.slice(0, -1) ?? "" }));
  const total = parts.reduce((sum, { figure }) => sum + Number(figure), 0);
  if (Math.abs(total - 100) > 100 * Number.EPSILON * parts.length) return null;
  return { line: row.line, approximately: /^approximately\b/i.test(row.value.trim()), parts };
}

export function readBusinessMix(table: Table) {
  const rows = mixRows(table);
  const amounts = currentAmounts(rows);
  const totals = amounts.filter((row) => WHOLE.test(row.label) && fiscalYear(row.period));
  const total = latestReportedItem(totals, (row) => row.period);
  const endMarketRows = rows
    .filter((row) => fiscalYear(row.period))
    .flatMap((row) => {
      const markets = endMarkets(row);
      return markets ? [{ ...markets, period: row.period }] : [];
    });
  const latestMarkets = total ? endMarketRows.filter((row) => row.period === total.period) : [];
  const markets = total
    ? latestMarkets.length === 1
      ? latestMarkets[0]
      : undefined
    : latestReportedItem(endMarketRows, (row) => row.period);
  const segments = total
    ? amounts.filter((row) => row.period === total.period && !WHOLE.test(row.label))
    : [];
  return {
    total,
    markets,
    segments:
      total &&
      total.amount.value > 0 &&
      new Set(segments.map((row) => row.label)).size === segments.length &&
      amountsMatch(segments, total.amount)
        ? segments
        : [],
  };
}
