import type { AgencyRating } from "../coverage/model";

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
export type SortSpec = { field: string; dir: "asc" | "desc" };
type CohortKey = (string | null)[];
type TypedCell = Record<"metric" | "period_label", string> & {
  unit?: string | null;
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
  instrumentCurrencies: string[];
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
export type HeatmapCell = { credit: number; valuation: number };
type Ratios = Record<string, TypedCell>;
type S = string | null;
type N = number | null;
type SN = string | number | null;
type Series = Record<string, { period?: string; value?: string | null }[]>;
export type StoredMeasure = "dm1W" | "dm1M" | "oas1M" | "dmSinceAsOf";
type StoredDetail = { traceId?: string; gapReason?: S; note?: S; dateBadge?: S };
export type MonitorValue = { value: SN; count: number; traceId?: string };
export type MonitorSector = {
  sector: string;
  total: number;
  factors: (MonitorValue & { label: string })[];
  medians: Partial<Record<"net_lev" | "ebitda_margin" | "market_1m", MonitorValue>>;
};
export type RatingBucket = {
  bucket: string;
  total: number;
  medians: Record<"netLev" | "grossLev" | "interestCover" | "dm" | "ytm", MonitorValue>;
};
export type TraceAction = (id: string, event: { target: Element }) => void;
export type QueryRow = {
  key: string;
  issuerKey?: string;
  name?: string | null;
  runAsOf?: string | null;
  cp1?: { ratio?: Ratios; ratios?: Record<string, Ratios>; series?: Series };
  size_currency?: S;
  sizeCurrency?: S;
  sizeUnit?: S;
  ratios?: Record<string, Ratios>;
  series?: Series;
  runState?: string;
  runSector?: S;
  currency?: S;
  assetClass?: S;
  taxonomy?: Partial<Record<"l1" | "l2" | "l3" | "sub_group" | "desk_group", S>> | null;
  composite?: S;
  ratingRank?: N;
  ratingBucket?: S;
  ratingOutlookWatch?: string | readonly string[] | null;
  ratings?: AgencyRating[];
  maturity?: { text?: S } | S;
  rv?: Record<string, SN | undefined>;
  runChanges?: { bottomLine?: S; keyFindings?: readonly string[] } | null;
  storedDeltas?:
    | (Partial<
        Record<"dm1W" | "dm1M" | "dmYtd" | "oas1W" | "oas1M" | "oasYtd" | "dmSinceAsOf", SN>
      > & {
        gapReason?: S;
        details?: Partial<Record<StoredMeasure, StoredDetail>>;
      })
    | null;
  status?: "proposed" | "blank" | "na";
  finalRecommendation?: string | null;
  proposedRecommendation?: string | null;
  rawCellRecommendation?: string | null;
  capped?: boolean;
  capReason?: string | null;
  creditScore?: number | null;
  valuationScore?: number | null;
  factors?: Record<string, number | null>;
  clearanceStatus?: string | null;
  postureStatus?: string | null;
  trendDirection?: string | null;
  covenants?: {
    tests?: { applies?: boolean | null; unit?: string; headroom?: string | number | null }[];
  };
};
type Excluded = [issuer: string, reason: string][];
type Quartile = "min" | "q1" | "median" | "q3" | "max";
type CohortStats = Record<Quartile, string> & {
  count: number;
  cohort_key: CohortKey;
  excluded: Excluded;
};
type ComplianceState = "compliant" | "watch" | "breached" | "unknown";
type PortfolioSummary = {
  matchedPositions: number;
  weightLabel: string | null;
  complianceCounts: Record<ComplianceState, number>;
  limits: (Record<"parameter" | "limit" | "currentExposure" | "headroom", string> & {
    state: ComplianceState;
  })[];
  uncoveredHoldings: {
    row: number;
    borrower: string | null;
    identifiers: string[];
    weight: string | null;
  }[];
};
type TrN = "upgrades" | "downgrades" | "unchanged" | "matched" | "total";
type TrW = "portfolioWeightedPrior" | "portfolioWeightedLatest";
type TrS = "priorMedianLabel" | "latestMedianLabel" | "gapReason" | "window" | `${TrW}Label`;
type RatingTransitions = Record<TrN, number> &
  Record<"priorMedianRank" | "latestMedianRank", N> &
  Partial<Record<TrS, S> & Record<`${TrW}Rank`, N>> & {
    hasComparison?: boolean;
    traceId?: string;
    portfolioWeightedPriorTraceId?: S;
    portfolioWeightedLatestTraceId?: S;
    trendPoints?: readonly {
      date: string;
      medianRank?: N;
      weightedRank?: N;
      traceId?: S;
      weightedTraceId?: S;
      weightedCount?: number;
      total?: number;
    }[];
  };
type RatingHistory = Partial<RatingTransitions> & {
  historyRetained?: boolean | null;
  snapshotCount?: number | null;
  historyAvailable?: boolean | null;
  partialWeight?: boolean;
  windows?: Partial<Record<"1M" | "3M" | "6M" | "1Y", RatingTransitions>>;
};
export type IndexStatRow = { indexName: string } & Partial<
  Record<"indexId" | "currency", S> &
    Record<"avgPrice" | "ytm" | "dm3y" | "oas" | "zSpread" | "delta1m", SN>
>;
type MonitorSummary = {
  medianRank: number | null;
  ratingTransitions?: RatingHistory | null;
  medianRankTraceId?: string;
  medianDmTraceId?: string;
  medianChangeTraceId?: string;
  sectors?: MonitorSector[];
  ratingBuckets?: RatingBucket[];
  excludedCount?: number;
  indexStatistics?: readonly IndexStatRow[] | null;
} & Record<"rated" | "cappedCount", number> &
  Record<"outlooks" | "runStates" | "recommendations", Record<string, number>> &
  Record<"rvLoaded" | "hasCovenants" | "hasDownside", boolean> &
  Record<"medianDm" | "medianChange", string | null>;
type SignalStory = Partial<Record<"headline" | "title" | "date", string | null>> & {
  id?: number | string;
};
type SignalGroup = { name?: string | null; count7d: number; stories: SignalStory[] };
export type QueryPayload = {
  portfolioSummary: PortfolioSummary | null;
  signalState: MetaPayload["signalState"];
  signalStories?: Record<string, SignalGroup>;
  monitor?: MonitorSummary;
  rows: QueryRow[];
  totalCount: number;
  unavailableFields?: { id: string; reason: string }[];
  excludedCounts: Record<"unverified" | "preview" | "missing", number>;
  cohortStats: CohortStats | null;
  cohortTraceId: string | null;
  cohortQualifyingCount: number;
  cohortExcluded: Excluded;
};
export type CoverageApiError = { error: string; message: string; currentRevision?: string | null };

type IssuerText = "runFolder" | "runSector" | "composite" | "traceId";
type RvText = "Loan Type" | "Asset Class" | "mid_3y_dm" | "mid_ytm";
export type IssuerDetail = QueryRow &
  Partial<Record<IssuerText, string | null>> & {
    taxonomy?: Partial<Record<"l1" | "l2" | "l3" | "sub_group" | "desk_group", string | null>>;
    ratings?: AgencyRating[];
    tranches?: (Partial<Record<"composite" | "assetClass", string | null>> & {
      key: string;
      maturity?: { text?: string | null };
      rv?: Partial<Record<RvText, string | number | null>>;
    })[];
  };
type TraceKey = "metric" | "period_label" | "unit" | "note" | "gap_reason" | "period";
type TraceMeta = "written_heading" | "raw_text" | "unit_raw" | "unit_kind" | "status" | "notes";
type TraceRef = "basis" | "qualification" | "value_decimal" | "source" | "statement_kind";
type TraceWho = "issuerKey" | "issuerName" | "exactNumerator" | "exactDenominator";
type ExtraOperand = "currency" | "quoteDate" | "weight" | "weightLabel";
type WrittenOperand = Partial<
  Pick<TypedCell, "origin"> &
    Record<TraceKey | TraceMeta | TraceRef | TraceWho | ExtraOperand, string | null>
> & { value?: string | number | null; physical_line?: number };
export type TraceOperand = { module: string; output: string; sha256: string } | WrittenOperand;
export type TracePage = {
  formula: string;
  totalOperands: number;
  operands: TraceOperand[];
  rounding?: string | null;
  result?: { exactNumerator?: string; exactDenominator?: string } | null;
};
