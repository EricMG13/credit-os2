export type ColumnGroup = "issuer" | "sector" | "rating" | "market" | "credit" | "news";

export interface CoverageColumn {
  key: string;
  header: string;
  group: ColumnGroup;
  numeric: boolean;
  isDefault: boolean;
  pinned: boolean;
}

// The Coverage data fields of the credit columns (coverage/model.ts F_NET, F_GROSS, F_SECURED, F_COVER;
// written out here because model.ts reads this list). A test pins the two to each other.
const NET = "cp-1/coverage-data/net-leverage";
const GROSS = "cp-1/coverage-data/gross-leverage";
const SECURED = "cp-1/coverage-data/secured-leverage";
const COVER = "cp-1/coverage-data/interest-cover";

// flags: "d" default, "n" numeric, "p" pinned.
const row = (key: string, header: string, group: ColumnGroup, flags = ""): CoverageColumn => ({
  key,
  header,
  group,
  numeric: flags.includes("n"),
  isDefault: flags.includes("d"),
  pinned: flags.includes("p"),
});

/**
 * The page's fixed columns, in the order the chooser lists them (phase-c-plan.md 3.5). `key` is the column id.
 * `fact:` and `delta:` rows are the credit columns' headings and place in the default list; the page still
 * adds one of each per Coverage data field of the reply (`allColumns`), under the heading written here.
 */
export const COVERAGE_COLUMNS: readonly CoverageColumn[] = [
  row("issuer", "Issuer", "issuer", "dp"),
  row("rv:bics", "L1/L2", "sector", "d"),
  row("rv:l3", "L3", "sector"),
  row("rv:sub-group", "Sub-Group", "sector"),
  row("sector", "Run sector", "sector"),
  row("rating", "Composite rating", "rating", "d"),
  row("agency:moodys", "Moody's", "rating"),
  row("agency:sp", "S&P", "rating"),
  row("agency:fitch", "Fitch", "rating"),
  row("rv:rating", "Index rtg", "rating"),
  row("mkt:dm", "3Y DM", "market", "dn"),
  row("rv:delta-1m", "Δ 1M", "market", "dn"),
  row("mkt:yield", "YTM", "market", "dn"),
  row(`fact:${NET}`, "Net lev", "credit", "dn"),
  row(`delta:${NET}`, "Δ Net lev YoY", "credit", "n"),
  row(`fact:${GROSS}`, "Total lev", "credit", "dn"),
  row(`delta:${GROSS}`, "Δ Total lev YoY", "credit", "n"),
  row(`fact:${SECURED}`, "Secured lev", "credit", "dn"),
  row(`delta:${SECURED}`, "Δ Secured lev YoY", "credit", "n"),
  row(`fact:${COVER}`, "Int cover", "credit", "dn"),
  row(`delta:${COVER}`, "Δ Int cover YoY", "credit", "n"),
  row("liquidity", "Liquidity (cash + undrawn)", "credit", "n"),
  row("mkt:size", "Size ($Mn)", "market", "n"),
  row("mkt:price", "3Y price", "market", "n"),
  row("mkt:spread", "3Y spread", "market", "n"),
  row("rv:margin", "Margin", "market", "n"),
  row("rv:maturity", "Maturity", "market"),
  row("rv:bid", "Bid", "market", "n"),
  row("rv:ask", "Ask", "market", "n"),
  row("rv:delta-1d", "Δ 1D", "market", "n"),
  row("rv:delta-1w", "Δ 1W", "market", "n"),
  row("rv:delta-3m", "Δ 3M", "market", "n"),
  row("rv:delta-6m", "Δ 6M", "market", "n"),
  row("rv:delta-1yr", "Δ 1YR", "market", "n"),
  row("rv:delta-ytd", "Δ YTD", "market", "n"),
  row("rv:loan-type", "Loan Type", "market"),
  row("rv:ranking", "Ranking", "market"),
  row("rv:public-private", "Public/Private", "market"),
  row("news", "News", "news", "dn"),
];

export const DEFAULT_COLUMN_KEYS: readonly string[] = COVERAGE_COLUMNS.filter(
  (c) => c.isDefault,
).map((c) => c.key);
