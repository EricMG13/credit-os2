import type { OutputEntry, Row } from "../../publishedReport";
import { cellAt, locate, said } from "./validationData";

const HEADERS = ["Instrument", "Rank", "Price", "Yield", "Quote date", "RV", "Bucket"];

const SHORT_RANK: Record<string, string> = {
  "first lien": "1L",
  "senior unsecured": "SU",
  "second lien": "2L",
  subordinated: "Sub",
};

/** The short rank for the four ranks the card names; any other rank stays as written. */
export const rankShort = (rank: string) => SHORT_RANK[rank.trim().toLowerCase()] ?? rank;

export type InstrumentRow = {
  instrument: string;
  /** The rank as written. */
  rank: string;
  rankShort: string;
  /** As written; null when the cell is a stated gap (`priceGap` has its reason) or empty. */
  price: string | null;
  priceGap: string | null;
  yield: string | null;
  yieldGap: string | null;
  /** The yield's unit: the Yield basis column states YTM, a percentage. */
  yieldUnit: "%";
  rv: string | null;
  rvGap: string | null;
  /** The Bucket column as written. */
  recommendation: string | null;
  recommendationGap: string | null;
  line: number;
};

function field(text: string | undefined) {
  const value = said(text);
  return {
    text: value.kind === "text" ? value.text : null,
    gap: value.kind === "gap" ? value.reason : null,
  };
}

/** CP-3's "Instrument data" in written row order. The market-level decision text is never read. A duplicated table is treated as absent (null). */
export function instrumentRows(entry: OutputEntry): InstrumentRow[] | null {
  const found = locate(entry, HEADERS);
  if (found.state !== "found") return null;
  const { table } = found;
  const at = (row: Row, header: string) => cellAt(table, row, header);
  return table.rows.map((row) => {
    const rank = (at(row, "Rank") ?? "").trim();
    const [price, rate, rv, bucket] = [
      field(at(row, "Price")),
      field(at(row, "Yield")),
      field(at(row, "RV")),
      field(at(row, "Bucket")),
    ];
    return {
      instrument: (at(row, "Instrument") ?? "").trim(),
      rank,
      rankShort: rankShort(rank),
      price: price.text,
      priceGap: price.gap,
      yield: rate.text,
      yieldGap: rate.gap,
      yieldUnit: "%",
      rv: rv.text,
      rvGap: rv.gap,
      recommendation: bucket.text,
      recommendationGap: bucket.gap,
      line: row.line,
    };
  });
}

/** The one Quote date every row writes; with rows that disagree, no date and the dates written. A duplicated table is treated as absent (null). */
export function pricesAsOf(entry: OutputEntry) {
  const found = locate(entry, HEADERS);
  if (found.state !== "found") return null;
  const { table } = found;
  const cells = table.rows.map((row) => field(cellAt(table, row, "Quote date")).text);
  const dates = [...new Set(cells.flatMap((date) => date ?? []))];
  const [only] = dates;
  if (only !== undefined && dates.length === 1 && cells.every((date) => date !== null))
    return { date: only };
  return dates.length === 0 ? null : { date: null, dates };
}
