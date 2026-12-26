// The frozen contracts of the Credit Snapshot HTML report: the payload written by
// credit_snapshot_payload.build_payload (spec 5.2, schema credit-snapshot-html/1) and the analyst's
// own state, saved beside it. A figure is the run's exact decimal text; missing is null, never zero.

import type { TrancheProposal, TrustStripData } from "@/pages/connected/publishedReport";

type Exact = string | null;

type TraceState = "source" | "note" | "limitation" | "gap";
type TraceKind = "copied" | "computed" | "entered at run start" | "analyst" | "gap";

export interface TraceEntry {
  state: TraceState;
  kind: TraceKind;
  moduleName: string | null;
  section: string | null;
  line: number | null;
  written: string | null;
  basis: string | null;
  operands: readonly { label: string; value: Exact }[];
  reason: string | null;
  d666Figures: readonly string[];
}

interface SnapshotMeta {
  issuer: string;
  issuerSlug: string;
  asOf: string;
  pathwayTitle: string;
  runKind: string;
  reportingCurrency: string | null;
  currencySymbol: string | null;
  unitLabel: string | null;
  hasActiveDeal: boolean;
  generatedNote: string;
}

// One drawn value and the key of its provenance in `sources.traceById`.
interface TracedValue {
  value: Exact;
  traceId: string;
}

interface Assessment extends TracedValue {
  label: string;
}

interface SnapshotHeader {
  company: TracedValue;
  sector: TracedValue;
  country: TracedValue;
  sponsors: TracedValue;
  shareholders: readonly TracedValue[];
  ratings: { moodys: TracedValue; sp: TracedValue; fitch: TracedValue };
  issuerFigi: TracedValue;
  assessments: readonly Assessment[];
}

export interface RecommendationPortfolio {
  key: string;
  name: string;
  asOf: string | null;
  state: "stored" | "not stored" | "unreadable";
  message: string;
  eligible: readonly string[];
  weight: Exact;
  weightNote: string;
  proposedCode: number | null;
  proposedName: string | null;
  heldToMw: boolean;
  breachedLimits: readonly string[];
  notReadLimits: readonly string[];
  medians: readonly {
    assetType: string;
    bucket: string;
    median: Exact;
    names: number;
    measure: string | null;
    underFive: boolean;
  }[];
  ratingLimits: readonly {
    parameter: string;
    outcomes: readonly { bucket: string; outcome: string }[];
  }[];
  priceFloors: readonly { parameter: string; floor: string }[];
  traceId: string;
}

export interface D666Review {
  label: string;
  ran: boolean;
  contradictions: readonly {
    factor: string;
    level: number;
    figures: readonly [string, string];
  }[];
}

interface CreditScoreSummary {
  score: number | null;
  scoreName: string | null;
  scoredCount: number;
  totalFactors: number;
  mean: Exact;
  floored: boolean;
  floorReason: string | null;
  gaps: readonly string[];
}

interface MatrixRules {
  table: readonly (readonly number[])[];
  recommendationNames: readonly string[];
  scoreNames: readonly string[];
  bandEdges: readonly number[];
  minScored: number;
  floorFactors: readonly string[];
  floorLevel: number;
  minNames: number;
}

interface Recommendations {
  portfolios: readonly RecommendationPortfolio[];
  d666Review: D666Review;
  creditScore: CreditScoreSummary;
  matrixRules: MatrixRules;
}

type ModelSectionName = "Income statement" | "Cash flow" | "Balance sheet" | "Credit metrics";
type FormatKind = "money" | "multiple" | "percent";

export interface KpiModelRef {
  section: ModelSectionName;
  rowId: string;
  primaryPeriodId: string;
  comparePeriodIds: readonly string[];
  formatKind: FormatKind;
}

interface KpiCard {
  value: Exact;
  display: string;
  unit: string | null;
  subline: readonly string[];
  modelRef: KpiModelRef | null;
  traceId: string;
}

type KpiKey =
  | "creditScore"
  | "valuation"
  | "ltmAdjEbitda"
  | "ltmNetLeverage"
  | "ltmInterestCover"
  | "liquidity";

interface Narrative {
  businessDescription: TracedValue;
  creditSummary: { strengths: readonly TracedValue[]; weaknesses: readonly TracedValue[] };
  recentPerformance: TracedValue;
  catalysts: {
    events: readonly { date: Exact; event: string; relevance: Exact; traceId: string }[];
    triggers: readonly { trigger: string; signal: Exact; traceId: string }[];
  };
  segmentMix: readonly MixSlice[];
  geoMix: readonly MixSlice[];
}

interface MixSlice extends TracedValue {
  label: string;
}

interface BridgeStep {
  label: string;
  value: Exact;
}

export const NEEDS_ADD_BACK_IDS = "needs add-back ids in the bridge";

interface EbitdaBridge {
  period: string | null;
  unit: string | null;
  reported: Exact;
  realisedAddBacks: readonly BridgeStep[];
  adjustmentsTotal: Exact;
  adjEbitda: Exact;
  unrealisedAddBacks: readonly BridgeStep[];
  unclassifiedAddBacks: readonly BridgeStep[];
  structuringEbitda: Exact;
  gapReason: string | null;
  traceId: string;
}

interface Transaction {
  rows: readonly {
    key: string;
    label: string;
    value: Exact;
    analystSlot: boolean;
  }[];
  traceId: string;
}

interface CapitalInstrument {
  id: string;
  name: string;
  currency: Exact;
  couponMargin: Exact;
  spreadBps: Exact;
  maturity: Exact;
  outstanding: Exact;
  structuringMultiple: Exact;
  multiple: Exact;
  figi: Exact;
  facilityRatings: Exact;
  bid: Exact;
  ask: Exact;
  proposedCode: number | null;
  proposedName: string | null;
  status: string;
  evShareComparable: boolean;
  traceId: string;
}

interface CapitalStructure {
  unit: string | null;
  evComparable: boolean;
  ltmAdjEbitda: Exact;
  ltmStructuringEbitda: Exact;
  instruments: readonly CapitalInstrument[];
  financeLeases: Exact;
  totalDebt: Exact;
  cash: Exact;
  netDebt: Exact;
  maturityWall: readonly { year: string; seniority: string; amount: string; currency?: string }[];
  maturityWallMixed?: boolean;
  traceId: string;
}

interface PeerRow {
  name: string;
  figures: Readonly<Record<string, Exact>>;
  bid: Exact;
  ask: Exact;
  mid: Exact;
  traceId: string;
}

interface RelativeValue {
  hasLoans: boolean;
  hasBonds: boolean;
  indexRow: PeerRow | null;
  issuerRows: readonly PeerRow[];
  peerRows: readonly PeerRow[];
  totalSelectedPeers: number;
  valuationPeers: readonly PeerRow[];
  marketGap: string | null;
  traceId: string;
}

interface ScorecardSummary {
  factors: readonly {
    factor: string;
    shortLabel: string;
    level: number | null;
    basis: string | null;
    traceId: string;
  }[];
  assessments: readonly Assessment[];
}

type PeriodGroup = "quarterly" | "ytd" | "historic" | "ltm" | "pf" | "base" | "downside";

export interface ModelPeriod {
  id: string;
  label: string;
  compactLabel: string;
  group: PeriodGroup;
  endDate: string | null;
  yearIndex: number | null;
}

export interface ModelCell {
  value: Exact;
  display: string;
  traceId: string | null;
  reason: string | null;
}

export interface ModelRow {
  id: string;
  label: string;
  display: string;
  style: string;
  groupParentId: string | null;
  editable: boolean;
  formatKind: FormatKind;
  unit: string | null;
  cells: Readonly<Record<string, ModelCell>>;
}

export interface ModelSection {
  id: string;
  title: string;
  rows: readonly ModelRow[];
}

// The next two mirror the Python dataclasses of plan section 2, so their keys are snake_case.
export interface ForecastYearBaseline {
  period_id: string;
  revenue: Exact;
  ebitda: Exact;
  interest: Exact;
  tax_wc?: Exact;
  cash_tax?: Exact;
  working_capital?: Exact;
  cfo: Exact;
  capex: Exact;
  fcf: Exact;
  closing_debt: Exact;
  closing_cash: Exact;
  undrawn: Exact;
  liquidity: Exact;
  net_debt: Exact;
  drivers: Readonly<Record<string, Exact>>;
}

export interface ForecastEngineSpec {
  ebitda_basis: "adj_ebitda" | "structuring_ebitda" | "reported_ebitda";
  downside_mode: "drivers" | "shock" | "none";
  outflow_signs: Readonly<Record<string, -1 | 1>>;
  anchor_period_id: string | null;
  anchor_revenue: Exact;
  anchor_closing_debt: Exact;
  anchor_closing_cash: Exact;
  anchor_undrawn: Exact;
  base_years: readonly ForecastYearBaseline[];
  downside_years: readonly ForecastYearBaseline[];
}

export interface AsReportedTable {
  title: string;
  columns: readonly string[];
  rows: readonly { label: string; cells: Readonly<Record<string, ModelCell>> }[];
}

interface SnapshotModel {
  unit: string | null;
  periods: readonly ModelPeriod[];
  sections: readonly ModelSection[];
  forecastEngine: ForecastEngineSpec;
  asReportedTables?: readonly AsReportedTable[];
}

// Provenance. Drawn only on the Sources tab and in the trace drawer.
interface SnapshotSources {
  runId: string;
  pathwayCode: string;
  traceById: Readonly<Record<string, TraceEntry>>;
  register: readonly Readonly<Record<string, Exact>>[];
  handoffDigests: readonly { moduleName: string; fileName: string; sha256: string }[];
  sourceDigests: readonly { fileName: string; sha256: string }[];
  limitations: readonly string[];
}

export interface SnapshotPayload {
  schema: "credit-snapshot-html/1";
  meta: SnapshotMeta;
  header: SnapshotHeader;
  recommendations: Recommendations;
  deal_hold?: string;
  trust_strip?: TrustStripData;
  tranche_proposals?: readonly TrancheProposal[];
  kpis: Readonly<Record<KpiKey, KpiCard>>;
  narrative: Narrative;
  ebitdaBridge: EbitdaBridge;
  transaction: Transaction | null;
  capitalStructure: CapitalStructure;
  relativeValue: RelativeValue;
  scorecard: ScorecardSummary;
  model: SnapshotModel;
  sources: SnapshotSources;
}

// --- The analyst's own state ----------------------------------------------------------------------

export type ViewMode = "edit" | "reader";

export interface PortfolioOverride {
  view: "Strong OW" | "Modest OW" | "MW" | "Modest UW" | "Strong UW" | "Pass" | null;
  confirmed: boolean;
}

export type DriverId =
  | "revenueGrowthPp"
  | "ebitdaMarginPp"
  | "capexPctRevenuePp"
  | "capexAmount"
  | "taxWcPp"
  | "cashTaxPct"
  | "workingCapitalPct"
  | "interestRateBps"
  | "distributions"
  | "acquisitions"
  | "debtRepayment";

// One delta per forecast year, Y1 first. An absent driver or a zero leaves the baseline untouched.
export interface CaseAssumptions {
  deltas: Readonly<Partial<Record<DriverId, readonly number[]>>>;
  allDeltas?: Readonly<Partial<Record<DriverId, number>>>;
  yearOverrides?: Readonly<Partial<Record<DriverId, Readonly<Record<number, number>>>>>;
  capexMode?: "percent" | "absolute";
  cashSweep: boolean;
}

export interface ModelAssumptionsState {
  base: CaseAssumptions;
  downside: CaseAssumptions;
}

export interface ModelCheckpoint {
  id: string;
  name: string;
  at: string;
  assumptions: ModelAssumptionsState;
  manualOverrides: Readonly<Record<string, number>>;
}

export interface AnalystState {
  schema: "credit-snapshot-analyst/1";
  initialMode: ViewMode;
  thesis: string;
  analystName: string;
  reviewDate: string;
  portfolios: Readonly<Record<string, PortfolioOverride>>;
  // Analyst-entered market and identifier slots, keyed by the slot's id.
  inputs: Readonly<Record<string, string>>;
  evMultiple: number | null;
  equityValue: number | null;
  assumptions: ModelAssumptionsState;
  // "rowId:periodId" to the analyst's figure.
  manualOverrides: Readonly<Record<string, number>>;
  checkpoints?: readonly ModelCheckpoint[];
}
