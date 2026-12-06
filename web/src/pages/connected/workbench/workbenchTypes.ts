type PortfolioIdentity =
  | { portfolioScope: "standing"; key: string }
  | { portfolioScope: "run"; key: string; runFolder: string };
export type ScopeSelector =
  | { kind: "all" }
  | { kind: "sector"; values: string[] }
  | { kind: "watchlist"; watchlistId: string }
  | ({ kind: "portfolio" } & PortfolioIdentity);
export type RecRefSelector =
  | { kind: "none" }
  | { kind: "standing"; key: string }
  | { kind: "watchlist"; watchlistId: string }
  | { kind: "run"; key: string; runFolder: string };
export type PeriodSelector = { kind: "latest" } | { kind: "group"; key: string };
type Scalar = string | number | boolean | null;
type FilterNode =
  | { op: "and" | "or"; children: FilterNode[] }
  | { op: "not"; child: FilterNode }
  | { op: "eq"; field: string; value: Scalar }
  | { op: "gt" | "gte" | "lt" | "lte"; field: string; value: string | number }
  | { op: "in"; field: string; values: Scalar[] }
  | {
      op: "between";
      field: string;
      min: string | null;
      max: string | null;
      includeMissing: boolean;
      unit?: string;
    }
  | { op: "contains_literal"; field: string; value: string }
  | { op: "is_missing"; field: string };
type SortSpec = { field: string; dir: "asc" | "desc" };
type CohortKey = (string | null)[];
type TypedCell = Record<"metric" | "period_label" | "unit", string> & {
  // The query carries Python's RatioValue projection, with Decimal serialized as text.
  value: string | null;
  origin: "stated" | "computed" | "missing";
  cohort_key: CohortKey | null;
} & Record<"note" | "gap_reason", string | null>;
export type CoverageEnvelope<T> = {
  schemaVersion: 2;
  snapshotRevision: string;
  generatedAt: string;
  warnings: string[];
  data: T;
};
type Listing = { name?: string; label?: string; as_of?: string | null };
type PortfolioListing = PortfolioIdentity & Listing;
type Facet = "runStates" | "runSectors" | "ratingBuckets" | "pathways" | "currencies";
export type MetaPayload = Record<Facet, string[]> & {
  totalCount: number;
  rvLoaded: boolean;
  taxonomy: Record<"l1" | "l2" | "l3" | "subGroup" | "deskGroup", string[]>;
  periods: string[];
  signalState: "ok" | "empty" | "stale" | "locked" | "disconnected" | "disabled" | null;
  portfolios: PortfolioListing[];
  recReferences: (Exclude<RecRefSelector, { kind: "none" }> & Listing)[];
  watchlists: Watchlist[];
};
type Watchlist = Record<"id" | "name" | "createdAt" | "updatedAt", string> &
  Record<"ownerId" | "revision", number> &
  Record<"shared" | "deskDefault" | "preset", boolean> & {
    kind: "issuers" | "instruments";
    items: string[];
  };
export type QuerySpec = {
  snapshotRevision?: string;
  scope?: ScopeSelector;
  recommendationReference?: RecRefSelector;
  periodKey?: string | null;
  filter?: FilterNode | null;
  sort?: SortSpec[];
  search?: string;
  page?: { offset?: number; limit?: number };
  mode?: "issuers" | "instruments";
  cohortMetric?: string;
  includeUnverified?: boolean;
  cohortKey?: CohortKey;
};
type Ratios = Record<string, TypedCell>;
export type QueryRow = {
  key: string;
  name?: string | null;
  runAsOf?: string | null;
  cp1?: { ratio: Ratios; ratios: Record<string, Ratios> };
  ratios?: Record<string, Ratios>;
  status?: "proposed" | "blank" | "na";
  finalRecommendation?: string | null;
};
type Excluded = [issuer: string, reason: string][];
type Quartile = "min" | "q1" | "median" | "q3" | "max";
type CohortStats = Record<Quartile, string> & {
  count: number;
  cohort_key: CohortKey;
  excluded: Excluded;
};
export type QueryPayload = {
  rows: QueryRow[];
  totalCount: number;
  excludedCounts: Record<"unverified" | "preview" | "missing", number>;
  cohortStats: CohortStats | null;
  cohortTraceId: string | null;
  cohortQualifyingCount: number;
  cohortExcluded: Excluded;
};
export type CoverageApiError = { error: string; message: string; currentRevision?: string | null };
