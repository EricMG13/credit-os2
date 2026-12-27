import type { DeskBands } from "@/utils/creditColour";
import type { AgencyRating } from "../coverage/AgencyMark";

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
export type PeriodSelector =
  | { kind: "latest" }
  | { kind: "group"; key: string }
  | { kind: "range"; start: string; end: string };
type Scalar = string | number | boolean | null;
export type FilterNode =
  | { op: "and" | "or"; children: FilterNode[] }
  | { op: "not"; child: FilterNode }
  | { op: "eq"; field: string; value: Scalar; includeMissing?: boolean }
  | { op: "gt" | "gte" | "lt" | "lte"; field: string; value: string | number }
  | { op: "in"; field: string; values: Scalar[] }
  | {
      op: "between";
      field: string;
      min: string | number | null;
      max: string | number | null;
      includeMissing?: boolean;
      unit?: string;
    }
  | { op: "contains_literal"; field: string; value: string }
  | { op: "is_missing"; field: string };
export type SortSpec = { field: string; dir: "asc" | "desc" };
type CohortKey = (string | null)[];
export type TypedCell = Record<"metric" | "period_label", string> & {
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
  creditBands?: DeskBands | null;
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
export type Watchlist = Record<"id" | "name" | "createdAt" | "updatedAt", string> &
  Record<"ownerId" | "revision", number> &
  Record<"shared" | "deskDefault" | "preset", boolean> & {
    kind: "issuers" | "instruments";
    items: string[];
  };
export type WatchlistWritePayload = Pick<Watchlist, "name" | "kind" | "items" | "shared"> &
  Partial<Pick<Watchlist, "deskDefault">>;
type SavedViewNotify = Record<"membership" | "news", boolean> & {
  levels: { field: string; op: "above" | "below"; level: string }[];
};
export type SavedViewV2 = Record<"id" | "name" | "subView", string> &
  Record<"owner" | "revision", number> &
  Record<"shared" | "deskDefault", boolean> & {
    schemaVersion: 2;
    lens: "monitor" | "screener" | "charts_compare" | "credit_risk" | "qualitative";
    scope: Exclude<ScopeSelector, { kind: "sector" }> | { kind: "sector"; sector: string };
    recommendationReference: RecRefSelector;
    period:
      | { mode: "latest" }
      | { mode: "group"; groupId: string }
      | { mode: "range"; start: string; end: string };
    columns: string[];
    sort: SortSpec[];
    filter: FilterNode;
    instrumentMatchMode: "same_tranche" | "any_tranche";
    notify?: SavedViewNotify;
    trend?: Record<"field" | "span" | "word", string>;
  };
export type SavedViewWritePayload = Omit<SavedViewV2, "id" | "owner" | "revision">;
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
type MonitorValue = { value: SN; count: number; traceId?: string };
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
type CovTest = Partial<
  Record<"name" | "test_date" | "waiver_status" | "gap_reason" | "financial_marker_label", S>
> &
  Partial<Record<"threshold" | "current" | "headroom" | "financial_marker", SN>> &
  Partial<{
    unit: string;
    test_direction: "max" | "min" | null;
    applies: boolean | null;
    bullet_eligible: boolean;
  }>;
type MatBar = { period: string; year?: number | null; amount: SN; unit: string } & Partial<
  Record<"seniority" | "gap_reason", S>
>;
type RecCls = { class_name: string; recovery_pct: SN } & Partial<
  Record<"claim" | "recovery_amount", SN>
> &
  Partial<{ unit: string; is_fulcrum: boolean; stacked: boolean; gap_reason: S }>;
export type QueryRow = {
  [field: `cp1.ratio.${string}`]: TypedCell | null | undefined;
  key: string;
  issuerKey?: string;
  tranches?: QueryRow[];
  traceId?: S;
  units?: Record<string, string>;
  scale?: S;
  completeness?: { report?: boolean };
  name?: string | null;
  runAsOf?: string | null;
  runFolder?: S;
  cp1?: { ratio?: Ratios; ratios?: Record<string, Ratios>; series?: Series };
  size_currency?: S;
  sizeCurrency?: S;
  sizeUnit?: S;
  ratios?: Record<string, Ratios>;
  series?: Series;
  runState?: string;
  pathway?: S;
  runSector?: S;
  currency?: S;
  assetClass?: S;
  taxonomy?: Partial<Record<"l1" | "l2" | "l3" | "sub_group" | "desk_group", S>> | null;
  composite?: S;
  ratingRank?: N;
  ratingBucket?: S;
  ratingOutlookWatch?: string | readonly string[] | null;
  ratings?: AgencyRating[];
  maturity?: { text?: S; value?: S } | S;
  rv?: Record<string, SN | undefined>;
  runChanges?: {
    bottomLine?: S;
    keyFindings?: readonly string[];
    limitations?: readonly string[];
  } | null;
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
  qualitativeText?: S;
  scorecardGap?: S;
  dealHold?: S;
  events?: readonly Record<string, string | null | undefined>[];
  withheldEventCount?: number;
  excludedSourceBearingCount?: number;
  covenants?: { tests?: CovTest[] };
  maturities?: {
    annual_bars: MatBar[];
    stacked_by_seniority: boolean;
    coverage_24m_status: string;
    liquidity_unit: S;
  } & Partial<Record<"seniority_note" | "coverage_24m_gap", S>> &
    Record<"total_liquidity" | "coverage_24m_ratio", SN>;
  downside?: {
    scenarios?: Record<"scenario_id" | "name" | "ebitda_decline" | "interest_increase", string>[];
    dumbbells: (Record<"metric" | "base_scenario" | "downside_scenario", string> & {
      base_value: SN;
      downside_value: SN;
      gap_reason?: S;
    })[];
  };
  recovery?: {
    scenarios?: Record<string, { scenario: string; fulcrum_class?: S; classes: RecCls[] }>;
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
  creditBands?: DeskBands | null;
  portfolioSummary: PortfolioSummary | null;
  signalState: MetaPayload["signalState"];
  signalStories?: Record<string, SignalGroup>;
  monitor?: MonitorSummary;
  rows: QueryRow[];
  totalCount: number;
  unavailableFields?: { id: string; reason: string }[];
  excludedCounts: Record<"unverified" | "preview" | "missing", number> & { marketOnly?: number };
  cohortStats: CohortStats | null;
  cohortTraceId: string | null;
  cohortQualifyingCount: number;
  cohortExcluded: Excluded;
};
export type CoverageApiError = { error: string; message: string; currentRevision?: string | null };

type IssuerText = "runSector" | "composite" | "traceId";
type RvText = "Loan Type" | "Asset Class" | "mid_3y_dm" | "mid_ytm";
export type IssuerDetail = Omit<QueryRow, "tranches"> &
  Partial<Record<IssuerText, string | null>> & {
    taxonomy?: Partial<Record<"l1" | "l2" | "l3" | "sub_group" | "desk_group", string | null>>;
    ratings?: AgencyRating[];
    tranches?: (Partial<Record<"composite" | "assetClass", string | null>> & {
      key: string;
      maturity?: { text?: string | null };
      rv?: Partial<Record<RvText, string | number | null>>;
    })[];
  };
type TraceKey = "metric" | "period_label" | "unit" | "note" | "gap_reason" | "period" | "group";
type TraceMeta = "written_heading" | "raw_text" | "unit_raw" | "unit_kind" | "status" | "notes";
type TraceRef = "basis" | "qualification" | "value_decimal" | "source" | "statement_kind";
type TraceWho = "issuerKey" | "issuerName" | "exactNumerator" | "exactDenominator";
type ExtraOperand = "currency" | "quoteDate" | "weight" | "weightLabel";
type WrittenOperand = Partial<
  Pick<TypedCell, "origin"> &
    Record<TraceKey | TraceMeta | TraceRef | TraceWho | ExtraOperand, string | null>
> & { value?: string | number | null; physical_line?: number };
export type TraceOperand = { module: string; output: string; sha256: string } | WrittenOperand;
export type LocalTrace = { formula: string; operands: readonly TraceOperand[] };
export type TracePage = {
  formula: string;
  totalOperands: number;
  operands: TraceOperand[];
  rounding?: string | null;
  result?: { exactNumerator?: string; exactDenominator?: string; operandGroup?: string } | null;
};

type SeriesMode = "raw" | "indexed" | "indexed_100" | "pct_change";
type SeriesContext = Pick<QuerySpec, "snapshotRevision" | "scope" | "recommendationReference">;
type SeriesFlags = Partial<Record<"clip" | "clipOutliers" | "includeForecast", boolean>>;
type SeriesOptions = { periods?: string[]; transform?: SeriesMode; anchorPeriod?: string | null };
export type SeriesRequest = SeriesContext &
  SeriesFlags &
  SeriesOptions &
  Record<"entities" | "metrics", string[]> &
  Partial<Record<"periodKind" | "rvOverlay", string>>;
type SeriesPoint = {
  date: string;
  value: string;
  dateSource: "workbook_cell" | "read_time";
  currency?: S;
};
type SeriesLine = Record<"entity" | "metric", string> &
  Record<"rawValues" | "transformedValues" | "displayValues", (string | null)[]> & {
    units: (string | null)[];
    origins: (TypedCell["origin"] | null)[];
    note: string | null;
    excludedFromTransform: boolean;
    exactFractions?: (Record<"exactNumerator" | "exactDenominator", string> | null)[];
    traceId?: string;
  };
export type SeriesCohortBucket = Record<"q1" | "median" | "q3", string> & { count: number };
export type RvHistory = Record<"entity" | "id" | "label" | "unit" | "instrumentId", string> & {
  points: SeriesPoint[];
};
export type SeriesPayload = {
  periods: string[];
  anchorPeriod: string | null;
  series: SeriesLine[];
  rvHistory?: RvHistory[];
};
export type CompareRequest = QuerySpec & { ids: string[]; benchmarkId?: string | null };
export type ComparePayload = {
  columns: (QueryRow & { isBenchmark: boolean; deltaVsBenchmark: Record<string, string> })[];
};
