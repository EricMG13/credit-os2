import { isNotSupplied, rvCellText, type RvCell } from "./rvCell";

export const INDEX_STATISTICS_COLUMNS = [
  "Market Value ($Bn)",
  "Avg Price",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "YTM",
  "3Y DM",
] as const;
export const SECTOR_AVERAGE_COLUMNS = [
  "# Issuers",
  "Size ($Mn)",
  "Margin",
  "Maturity",
  "Bid",
  "Ask",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "Mid YTM",
  "Mid 3Y DM",
] as const;
export const RATING_BUCKETS = [
  "Ba2",
  "Ba3",
  "B1",
  "B2",
  "B3",
  "Caa1",
  "Caa2",
  "Caa3",
  "WR",
] as const;

export type IndexStatisticsColumn = (typeof INDEX_STATISTICS_COLUMNS)[number];
export type SectorAverageColumn = (typeof SECTOR_AVERAGE_COLUMNS)[number];
export type RatingBucket = (typeof RATING_BUCKETS)[number];

export interface IndexStatisticsRow {
  name: string;
  values: Readonly<Partial<Record<IndexStatisticsColumn, RvCell>>>;
}
export interface SectorAverageRow {
  bucket: RatingBucket;
  values: Readonly<Partial<Record<SectorAverageColumn, RvCell>>>;
}

/** Proposed (O-19): the compact depth's columns. */
export const INDEX_STATISTICS_COMPACT: readonly IndexStatisticsColumn[] = ["Δ 1M", "YTM", "3Y DM"];
export const SECTOR_AVERAGES_COMPACT: readonly SectorAverageColumn[] = [
  "# Issuers",
  "Mid YTM",
  "Mid 3Y DM",
];

export interface PanelTable {
  head: string[];
  rows: { label: string; cells: string[] }[];
}

type Values<C extends string> = Readonly<Partial<Record<C, RvCell>>>;

/** The table for one depth, or null when no row supplies any value in any schema column. */
function buildTable<C extends string, R>(
  first: string,
  rows: readonly R[],
  labelOf: (row: R) => string,
  valuesOf: (row: R) => Values<C>,
  all: readonly C[],
  compact: readonly C[],
  depth: "compact" | "detailed",
): PanelTable | null {
  const supplied = rows.some((row) => all.some((c) => !isNotSupplied(valuesOf(row)[c])));
  if (!supplied) return null;
  const columns = depth === "compact" ? compact : all;
  return {
    head: [first, ...columns],
    rows: rows.map((row) => ({
      label: labelOf(row),
      cells: columns.map((c) => rvCellText(valuesOf(row)[c])),
    })),
  };
}

export function indexStatisticsTable(
  rows: readonly IndexStatisticsRow[],
  depth: "compact" | "detailed",
): PanelTable | null {
  return buildTable(
    "Index",
    rows,
    (r) => r.name,
    (r) => r.values,
    INDEX_STATISTICS_COLUMNS,
    INDEX_STATISTICS_COMPACT,
    depth,
  );
}

export function sectorAveragesTable(
  rows: readonly SectorAverageRow[],
  depth: "compact" | "detailed",
): PanelTable | null {
  const seen = new Set<RatingBucket>();
  for (const { bucket } of rows) {
    if (!RATING_BUCKETS.includes(bucket)) throw new Error(`rating bucket ${bucket} is not offered`);
    if (seen.has(bucket)) throw new Error(`rating bucket ${bucket} is given more than once`);
    seen.add(bucket);
  }
  const ordered = RATING_BUCKETS.flatMap((b) => rows.filter((r) => r.bucket === b));
  return buildTable(
    "Rating",
    ordered,
    (r) => r.bucket,
    (r) => r.values,
    SECTOR_AVERAGE_COLUMNS,
    SECTOR_AVERAGES_COMPACT,
    depth,
  );
}
