export type ColumnGroup = "issuer" | "sector" | "rating" | "market" | "credit" | "news";

export interface CoverageColumn {
  key: string;
  header: string;
  group: ColumnGroup;
  numeric: boolean;
  isDefault: boolean;
  pinned: boolean;
}

// flags: "d" default, "n" numeric, "p" pinned.
const row = (key: string, header: string, group: ColumnGroup, flags = ""): CoverageColumn => ({
  key,
  header,
  group,
  numeric: flags.includes("n"),
  isDefault: flags.includes("d"),
  pinned: flags.includes("p"),
});

export const COVERAGE_COLUMNS: readonly CoverageColumn[] = [
  row("issuer", "Issuer", "issuer", "dp"),
  row("bics", "L1/L2", "sector", "d"),
  row("subSector", "L3", "sector"),
  row("subGroup", "Sub-Group", "sector"),
  row("sector", "Sector", "sector"),
  row("rating", "Rating", "rating", "d"),
  row("moodys", "Moody's", "rating"),
  row("sp", "S&P", "rating"),
  row("fitch", "Fitch", "rating"),
  row("indexRating", "Index rtg", "rating"),
  row("rvRating", "RV book rating", "rating"),
  row("dm3y", "3Y DM", "market", "dn"),
  row("delta1m", "Δ 1M", "market", "dn"),
  row("ytm", "YTM", "market", "dn"),
  row("netLev", "Net lev", "credit", "dn"),
  row("netLevYoY", "Δ Net lev YoY", "credit", "n"),
  row("totalLev", "Total lev", "credit", "dn"),
  row("cover", "Cover", "credit", "dn"),
  row("liquidity", "Liquidity", "credit", "n"),
  row("size", "Size ($Mn)", "market", "n"),
  row("margin", "Margin", "market", "n"),
  row("maturity", "Maturity", "market"),
  row("bid", "Bid", "market", "n"),
  row("ask", "Ask", "market", "n"),
  row("delta1d", "Δ 1D", "market", "n"),
  row("delta1w", "Δ 1W", "market", "n"),
  row("delta3m", "Δ 3M", "market", "n"),
  row("delta6m", "Δ 6M", "market", "n"),
  row("delta1yr", "Δ 1YR", "market", "n"),
  row("deltaYtd", "Δ YTD", "market", "n"),
  row("loanType", "Loan Type", "market"),
  row("ranking", "Ranking", "market"),
  row("publicPrivate", "Public/Private", "market"),
  row("news", "News", "news", "dn"),
];

export const DEFAULT_COLUMN_KEYS: readonly string[] = COVERAGE_COLUMNS.filter(
  (c) => c.isDefault,
).map((c) => c.key);

const KNOWN = new Set(COVERAGE_COLUMNS.map((c) => c.key));

/** Known keys in catalogue order (Issuer always first), then unknown keys in the order given. */
function normalise(keys: readonly string[]): { known: string[]; unknown: string[] } {
  const wanted = new Set(keys);
  wanted.add("issuer");
  return {
    known: COVERAGE_COLUMNS.filter((c) => wanted.has(c.key)).map((c) => c.key),
    unknown: [...new Set(keys.filter((k) => !KNOWN.has(k)))],
  };
}

export function chosenColumns(keys: readonly string[] | null): {
  columns: CoverageColumn[];
  unknown: string[];
} {
  const { known, unknown } = normalise(keys ?? DEFAULT_COLUMN_KEYS);
  const wanted = new Set(known);
  return { columns: COVERAGE_COLUMNS.filter((c) => wanted.has(c.key)), unknown };
}

export function toggleColumn(keys: readonly string[] | null, key: string): string[] {
  const base = keys ?? DEFAULT_COLUMN_KEYS;
  if (!KNOWN.has(key) && !base.includes(key)) {
    throw new Error(`toggleColumn: "${key}" is not an offered column`);
  }
  const next =
    key === "issuer" ? base : base.includes(key) ? base.filter((k) => k !== key) : [...base, key];
  const { known, unknown } = normalise(next);
  return [...known, ...unknown];
}
