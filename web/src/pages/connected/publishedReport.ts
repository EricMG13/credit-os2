import type { DeskBands } from "@/utils/creditColour";
import type { NumberContext } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { LIBRARY_ADDRESS, requestAhead, snapshotAddress } from "./ahead";
import { moduleCodeName, pathwayName, RequestError, type SourceOrigin } from "./api";
import { drawnEntry } from "./drawnNames";
import { asOfDate } from "./runFigures";
import { changeSign, changeText } from "./signal";
import { withUnit } from "./moneyUnits";
export { unitLabel, withUnit, writtenUnit } from "./moneyUnits";

export type Row = { line: number; cells: string[] };
export type Table = {
  type: "table";
  line: number;
  headers: string[];
  rows: Row[];
  tableId?: string;
};

export const UNIDENTIFIED_EVENT_ROWS = "The event table does not identify each event row.";

/** Whether every row has its own Evidence line, after the table's. */
export function identifiesEachRow(table: Table) {
  const lines = table.rows.map(({ line }) => line);
  return (
    lines.every((line) => Number.isSafeInteger(line) && line > table.line) &&
    new Set(lines).size === lines.length
  );
}

const EMAIL_HEADER = /^[ \t]*(?:From|Sent|Subject|To|Message-ID|Received):[^\r\n]*(?:\r?\n|$)/gim;

export function withoutEmailHeaders(text: string) {
  return text.replace(EMAIL_HEADER, "");
}

type Paragraph = { type: "text"; line: number; end: number; text: string };
export type Block =
  | Table
  | Paragraph
  | { type: "equity"; line: number; text?: string }
  | { type: "tableError"; line: number; message: string; raw: string };
export type Section = {
  heading: string;
  level: number;
  line: number;
  blocks: Block[];
  /** Set by `outputEntries` (ruling M2): a credit screening CP-L10 section that is not a finding. */
  register?: true;
  /** Set by `outputEntries`: one of the five screens, drawn by the credit screening lead. */
  screen?: true;
};
const FILE_EXTENSIONS = "jsonl?|x?html?|xml|pdf|docx?|xlsx?|xlsm|csv|tsv|pptx?|txt|md|zip";
const FILE_MARKER = new RegExp(String.raw`[;,|\n]|\.(?:${FILE_EXTENSIONS})\b`, "gi");
// Replacement offsets increase. Scan each delimiter or extension once to find a file ahead.
function fileAheadIn(text: string) {
  const markers = text.matchAll(FILE_MARKER);
  let next = markers.next().value;
  return (offset: number) => {
    while (next && next.index < offset) next = markers.next().value;
    return next?.[0].startsWith(".") ?? false;
  };
}
/** Drops the code from "Name (CP-x)" in handoff text; a code inside a stored file name or bare in a sentence stays. */
export function plainModuleNames(text: string) {
  const fileAhead = fileAheadIn(text);
  return text.replace(/ \(CP-[A-Za-z0-9]+\)/g, (code, at: number) =>
    fileAhead(at + code.length) ? code : "",
  );
}
// A standalone run of module codes ("CP-1" or "CP-1/CP-2", in either case): nothing path-like or
// word-like touches it.
const STANDALONE_CODES =
  /(?<![\w\-\\/.])CP-[A-Z0-9]+(?:\/CP-[A-Z0-9]+)*(?![\w\-\\/])(?!\.[A-Za-z])/gi;
// A bracketed code after text: " (CP-x)".
const BRACKETED_CODE = / \((CP-[A-Za-z0-9]+)\)/gi;
/** The module's name for a code in either case; a code the page does not know stays as written. */
function nameOfCode(code: string, pathway?: string | null) {
  return moduleCodeName(code.toUpperCase(), pathway) ?? code;
}
/**
 * Findings-page text: a " (CP-x)" right after that module's own name is dropped, after any other
 * words it becomes " (<module name>)" (an unknown code stays), then each standalone known code
 * becomes the module's name. A code inside a stored file name stays. A code in lower case ("cp-2a")
 * reads as the upper-case code does; a gap id or a run code is not a module code (`containsReference`).
 */
export function readerText(text: string, pathway?: string | null) {
  const fileAhead = fileAheadIn(text);
  const bracketed = text.replace(BRACKETED_CODE, (match, code: string, at: number) => {
    const name = nameOfCode(code, pathway);
    if (name === code || fileAhead(at + match.length)) return match;
    const before = text.slice(Math.max(0, at - name.length), at);
    return before.toLowerCase() === name.toLowerCase() ? "" : ` (${name})`;
  });
  const bracketedFileAhead = fileAheadIn(bracketed);
  return bracketed.replace(STANDALONE_CODES, (run, at: number, whole: string) => {
    const kept = whole[at - 2] === " " && whole[at - 1] === "(" && whole[at + run.length] === ")";
    if (kept && bracketedFileAhead(at + run.length + 1)) return run;
    return run.replace(/CP-[A-Z0-9]+/gi, (code) => nameOfCode(code, pathway));
  });
}
export const CONFIDENCE_INPUTS = "Confidence inputs";
export const FORECAST_INPUTS = "Forecast inputs (machine-readable)";
type FigureRef = Record<string, unknown> & { table: number };
type Output = {
  id: string;
  run?: string;
  module: string;
  label: string;
  href: string;
  sha256: string;
  issue?: string | null;
  parseError?: string;
  tableWarnings?: string[];
  summary?: { bottomLine: string; confidence: string; limitation: string; line: number } | null;
  state?: { established: boolean | null; declared: string | null };
  charts?: FigureRef[];
  chartGaps?: FigureRef[];
  events?: FigureRef[];
  maps?: FigureRef[];
  confidence?: { value: number; band: string } | { missing: string };
  /** Exact inputs accepted by the scorer and its method, projected from the same handoff bytes. */
  confidenceTrace?: {
    inputs: { label: string; value: string }[];
    method: { label: string; value: string }[];
    /** Exact source prose/locators, selected with the accepted scorer's section rules. */
    section?: Section;
  };
};
export type OutputEntry = { output: Output; sections: Section[]; selected: boolean };
type Link = { href: string; label: string };
type Source = {
  href?: string | null;
  sourceWarning?: string | null;
  name: string;
  type: string | null;
  documentDate: string | null;
  readBy: string[];
  sha256: string | null;
  /** Where a file fetched at run start or written from publishers' answers came from; absent or null otherwise. */
  origin?: SourceOrigin | null;
};
type Chip = {
  quote_found?: boolean | null;
  href?: string | null;
  pageHref?: string | null;
  label: string | null;
  quote: string | null;
  excerpt: string | null;
  file: string | null;
  source: string | null;
  sha256: string | null;
  reason: string | null;
};
type Side = { value: string | number | null; unit?: string | null; period?: string | null };
type Measure = {
  key: string;
  label: string;
  prior?: Side | null;
  current?: Side | null;
  difference?: number | string | null;
  same_period?: boolean;
  comparable?: string;
  unit?: string | null;
  reason?: string | null;
};
type ComparisonRun = { as_of: string; pathway: string; format?: string };
export type MaturityProfile = {
  unit: string;
  rows: { period: string; prior: string | null; current: string | null }[];
};
type ModuleComparison = {
  module: string;
  title: string;
  ran_prior: boolean;
  ran_current: boolean;
  prior_bottom_line: string | null;
  current_bottom_line: string | null;
};
type HistoryRun = Pick<ComparisonRun, "as_of" | "pathway"> & { run: string };
type HistorySource = { module: string | null; sha256: string | null };
export type HistoryPoint = HistoryRun & {
  label?: string;
  value: string | null;
  period?: string | null;
  unit?: string | null;
  definition?: string | null;
  definition_written?: string | null;
  definition_resolved?: boolean;
  reason?: string | null;
  source?: HistorySource;
};
type CreditDirectionSide = {
  run: string;
  as_of: string;
  assessment: string | null;
  source: { module: "CP-2"; sha256: string } | null;
};
type CreditDirectionComparison = {
  state: "comparable" | "not_comparable" | "not_assessed";
  reason: string;
  earlier: CreditDirectionSide;
  current: CreditDirectionSide;
  source: { module: "CP-8"; sha256: string; line: number | null };
};
export type PublishedChanges = {
  first_run?: boolean | null;
  note?: string | null;
  problem?: string | null;
  pack?: {
    schema?: string;
    measures?: Measure[];
    omitted?: Record<string, string>;
    prior?: ComparisonRun & { run: string };
    current?: ComparisonRun;
    maturity_profile?: MaturityProfile;
    modules?: ModuleComparison[];
    run_history?: HistoryRun[];
    overflow_count?: number;
    measure_series?: { key: string; label: string; points: HistoryPoint[] }[];
    limitations_history?: (HistoryRun & {
      items: { text: string; source?: HistorySource }[];
    })[];
  } | null;
  verdicts?: {
    modules?: Record<string, { status: string; cause: string; why: string }>;
    measures?: Record<
      string,
      { kind: string; label: string; reason?: string | null; analysis_change?: string | null }
    >;
    credit_direction?: CreditDirectionComparison | null;
  } | null;
};
type Model = {
  id: string;
  issuerKey: string;
  runId: string | null;
  runFolder: string | null;
  sources: { run?: string; output?: string; role: string; sha256?: string | null; path?: string }[];
  cashflow: { limits: string[] } | null;
  register?: {
    heading: string;
    intro: string | null;
    headers: string[];
    rows: string[][];
    /** The parser's fault message when the register may be truncated by an unclosed comment. */
    warning?: string;
  } | null;
  /** The parser's fault message when an unclosed comment may have hidden the register (none was read). */
  registerFault?: string;
  mode?: string;
  scope?: string | null;
  href: string;
  download: string;
};
export type ScriptCheckOutcome = {
  figure: string | null;
  register: string | null;
  row: string | null;
  status: string;
  reason: string | null;
  script: string | null;
  stated: string | null;
  recomputed: number | null;
  recomputedLabel: string | null;
  tolerance: number | null;
  unit: string | null;
};
export type ScriptCheckRecord = {
  module: string;
  attempt: number;
  response: string | null;
  counts: { status: string; n: number }[];
  scripts: { name: string; sha256: string | null }[];
  outcomes: ScriptCheckOutcome[];
};

export type PublishedLead = {
  module: string;
  output: string;
  sha256: string;
  line: number;
  text: string;
};
type AssessmentScope = "standard" | "partial" | "unverified";
type ActionTreatment = {
  output: string;
  sha256: string;
  state: "withheld";
  scope: "committee" | "instrument";
  reason: string;
};

/** A deterministic calculation of retained inputs in a read-only test preview. */
type ForecastReplay = {
  foundationDigest: string;
  forecastDigest: string;
  cashflow: unknown;
  reconciliation: string;
  calculationLine: number;
};

// Mirrors the sealed-pack portal allowlist in deploy_workflow/intel/sanitize.py.
export const APPROVED_PORTAL_HOSTS: ReadonlySet<string> = new Set([
  "app.creditsights.com",
  "www.creditsights.com",
  "levfininsights.com",
  "www.capitaliq.spglobal.com",
  "www.spglobal.com",
  "www.moodys.com",
  "ratings.moodys.com",
  "www.fitchratings.com",
  "www.fitchsolutions.com",
  "blinks.bloomberg.com",
  "www.bloomberg.com",
  "www.rbccm.com",
  "ny.matrix.ms.com",
  "www.morganstanley.com",
  "neo.ubs.com",
  "www.ubs.com",
  "globalmarkets.bnpparibas.com",
  "marquee.gs.com",
]);

const PORTAL_URL = /^https:\/\/([a-z0-9.-]+)(?::443)?(?:\/[^?#]*)?(?:\?([^#]*))?$/;
const ARTICLE_PARAM = /^(?:docid|id|articleid)=[A-Za-z0-9_-]+$/i;

/** Admits only HTTPS links to approved portals on the standard port, without userinfo or whitespace. */
export function safeVendorHttpsUrl(url: string | null | undefined): string | null {
  if (
    typeof url !== "string" ||
    Array.from(url).length > 2048 ||
    /[;#\u0000-\u001f\u007f\p{White_Space}]/u.test(url)
  )
    return null;

  const match = PORTAL_URL.exec(url);
  if (!match?.[1] || !APPROVED_PORTAL_HOSTS.has(match[1])) return null;
  const query = match[2];
  if (query !== undefined && !query.split("&").every((pair) => ARTICLE_PARAM.test(pair))) {
    return null;
  }
  return url;
}

export type NewsPackLink = {
  citationId: string;
  displayOnlyUrl: string;
  badge: string;
  fetchEligible: boolean;
  sourceName: string | null;
  title: string | null;
  publishedAt: string | null;
};

export type NewsPackEvidence = {
  windowLabel: string;
  windowFrom: string | null;
  windowTo: string | null;
  asOf: string | null;
  lookbackPreset: string | null;
  links: Record<string, NewsPackLink>;
};

/** A report snapshot can lack the Evidence section while still carrying module handoffs. */
export function publishedNewsPack(run?: { evidence?: { newsPack?: NewsPackEvidence | null } }) {
  return run?.evidence?.newsPack ?? null;
}

/** One module of a run. `auditMarker` and `compactionLine` are what its delivered view.json states
 * (the store's `moduleNotes`): CP-5's findings against it as counts by severity and a link, and the
 * line delivery wrote when it was written after its context was summarised; absent when none. */
export type PublishedModule = {
  outputs: string[];
  default: string | null;
  auditMarker?: { counts: [string, number][]; href: string };
  compactionLine?: string;
};

type ReadinessBlocker = {
  id: string;
  item: string;
  severity: "blocking" | "conditional";
  module: string;
  locator: string;
};

/** The version 1 TrustStripDto wire shape. Band decisions belong to the host. */
export type TrustStripData = {
  schema_version: "1";
  legacy_archive?: boolean;
  legacy?: boolean;
  evidence: {
    deal_stage: "pre_launch" | "marketed" | "priced" | "executed" | "secondary";
    band: "Full" | "Working" | "Preliminary" | "Sparse";
    core_present: number;
    core_due: number;
    supp_present: number;
    supp_due: number;
    solvency_core_ok: boolean;
    not_yet_due?: readonly string[];
    missing_due?: readonly string[];
  } | null;
  grounding: {
    band: "Strong" | "Moderate" | "Weak" | "Unusable" | "Not Assessed";
    assessable: number;
    verified_assessable: number;
    critical_errors: number;
    material_errors: number;
    minor_errors: number;
    expected_absences?: number;
    insufficient_info_disclosures?: number;
  };
  readiness: {
    band: "Ready" | "Conditional" | "Not Decidable";
    blocking_count: number;
    conditional_count: number;
    blockers: readonly ReadinessBlocker[];
  };
};

type ValuationBand = "Very Cheap" | "Cheap" | "Fair" | "Rich" | "Very Rich" | "Withheld";

/** CohortProposalDto. Decimal values cross the wire as exact strings. */
export type TrancheProposal = {
  instrument_id: string;
  uncapped_call: string;
  mandate_adjusted_call?: string | null;
  mandate_cap_reason?: string | null;
  action_bias?:
    | "Overweight"
    | "Modest OW"
    | "Marketweight"
    | "Modest UW"
    | "Underweight"
    | "Avoid"
    | "Buy"
    | "Hold"
    | "Sell"
    | "Unclassified";
  provisional?: boolean;
  indicative_badge?: string | null;
  valuation: {
    instrument_id: string;
    valuation_band: ValuationBand;
    wide_band?: ValuationBand | null;
    spread_diff_bps?: string | null;
    wide_diff_bps?: string | null;
    indicative_badge?: string | null;
    withheld_reason?: string | null;
    peer_issuer_count?: number;
  };
  credit_score: {
    status: "Full" | "Provisional" | "Not Scored";
    composite_score: string | null;
    scored_count: number;
    total_factors?: number;
    liquidity_scored: boolean;
    maturity_scored: boolean;
    missing_core_factors?: readonly string[];
    risk_floor_applied?: boolean;
  };
};

export type PublishedRun = {
  history?: {
    modules: string[];
    earlierFormat: boolean;
    earlierMethods: boolean;
    firstModelCall?: { started: string; attempt: number | null };
  };
  publicationVerified?: boolean;
  deliveryDigest?: string | null;
  lead?: PublishedLead | null;
  assessmentScope?: AssessmentScope;
  publishedAt?: string | null;
  executionMode?:
    "host-session" | "retained-response-replay" | "synthetic" | "live-provider" | null;
  forecastReplay?: ForecastReplay;
  /** Why the run withheld its forward model, as its completion record states it. */
  forecastWithheld?: string;
  deal_hold?: string;
  trust_strip?: TrustStripData | null;
  tranche_proposals?: readonly TrancheProposal[] | null;
  scope?: string;
  actionTreatment?: Partial<Record<"CP-6" | "CP-3", ActionTreatment>>;
  folder: string;
  issuer: string;
  issuerKey?: string | null;
  issuerHeading?: string | null;
  title: string;
  period: string;
  asOf: string | null;
  pathway: string | null;
  /** The modules the run asked for, as its manifest records them (a custom run's completed list,
   * with CP-8 last when it compared); none when the manifest records none. */
  requested?: string[] | null;
  modules: Record<string, PublishedModule>;
  record?: {
    steps: { module: string; started?: string | null; accepted?: string | null }[];
  } | null;
  changes?: PublishedChanges | null;
  /** The methods that changed since this run ran, one "<module>: <detail>" line each (the store's
   * `method_changes`); none or empty when the run is on today's methods. */
  methodChanges?: string[] | null;
  evidence: {
    scriptChecks?: ScriptCheckRecord[];
    newsPack?: NewsPackEvidence | null;
    sources: Source[];
    unused: Source[];
    unrecorded: Source[];
    noSourcesModules: string[];
    handoffs: { module: string; name: string; href: string }[];
    zip: string | null;
    downloads: Link[];
    record: {
      hashes: { name: string; sha256: string }[];
      instructions: { module: string; href: string | null; sha256: string | null }[];
      calls: {
        module: string | null;
        attempt: number | null;
        started: string | null;
        http_status: number | null;
        error_class: string | null;
        settled_usd: string | null;
      }[];
      cap: number | string | null;
    };
  };
};

/** A historical score cannot establish any of the three axes. Keep it on the legacy path. */
export function trustStripOf(run: Pick<PublishedRun, "trust_strip">) {
  return run.trust_strip ?? { legacy: true as const };
}

type Metric = {
  basis?: string;
  value?: number | string | null;
  unit?: string | null;
  period?: string | null;
  /** The heading the catalogue states the figure under, set when it is not the plain name (the adjusted twin). */
  label?: string;
  /** The same metric one year earlier, and `current - prior` as the back end computed it. */
  prior?: { value: string; period: string };
  change?: string;
};
export type CatalogueRating = {
  label: string;
  agency: string;
  scope: "issuer" | "facility";
  outlook: string;
  date: string;
};
export type CatalogueRun = {
  id: string;
  name: string;
  issuer: string;
  ticker?: string | null;
  title: string;
  date: string;
  /** A reply may omit it: none stated. */
  sector?: string;
  period: string;
  metrics: Record<string, Metric>;
  /** The ratings the analyst entered at run start; absent means none. */
  ratings?: CatalogueRating[];
};
export type Snapshot = {
  reportFolder?: string;
  catalogue: { real: CatalogueRun[] };
  workspace: {
    runs: Record<string, PublishedRun>;
    outputs: Record<string, Output>;
    handoffs: Record<string, Section[]>;
    models: Model[];
  };
  chips: Record<string, Chip[]>;
  preview?: { reason: string };
  /** The temperature bands an admin changed; absent where the defaults stand. */
  creditBands?: DeskBands;
};

export type LibraryIndex = {
  catalogue: Snapshot["catalogue"];
  workspace: {
    runs: Record<string, LibraryRun>;
  };
  preview?: Snapshot["preview"];
};

export type LibraryRun = Pick<
  PublishedRun,
  | "folder"
  | "issuerKey"
  | "pathway"
  | "publicationVerified"
  | "lead"
  | "assessmentScope"
  | "publishedAt"
>;

export function publishedRunForFolder<Run extends { folder: string }>(
  runs: Record<string, Run>,
  folder: string,
) {
  const exact = Object.entries(runs).filter(([, run]) => run.folder === folder);
  return exact.length === 1 ? exact[0] : undefined;
}

export async function getLibraryIndex(signal: AbortSignal): Promise<LibraryIndex | null> {
  const response = await requestAhead(LIBRARY_ADDRESS, signal);
  if (!response.ok) throw new Error("The published library could not be loaded.");
  return (await response.json()) as LibraryIndex | null;
}

export async function getSnapshot(signal: AbortSignal, folder?: string): Promise<Snapshot | null> {
  const response = await requestAhead(snapshotAddress(folder), signal);
  if (!response.ok)
    throw new RequestError("The published report could not be loaded.", response.status);
  return (await response.json()) as Snapshot | null;
}

export function outputEntries(
  snapshot: Snapshot,
  run: PublishedRun,
  routeKey: string,
): OutputEntry[] {
  return Object.entries(run.modules).flatMap(([moduleId, module]) =>
    module.outputs.flatMap((id) => {
      const output = snapshot.workspace.outputs[id];
      return output && output.module === moduleId && (!output.run || output.run === routeKey)
        ? [
            drawnEntry({
              output,
              sections: screeningSections(
                snapshot.workspace.handoffs[output.sha256] ?? [],
                run.pathway === "credit_screening" && moduleId === "CP-L10",
              ),
              selected: module.default === id,
            }),
          ]
        : [];
    }),
  );
}

export const SCREEN_TITLES = [
  "Financial change screen",
  "Credit screen",
  "Liquidity and forward-risk screen",
  "Security opportunity screen",
  "Creditor-document screen",
] as const;

/** Ruling M2: in a credit screening CP-L10 handoff, a finding other than the five screens is a register. */
function screeningSections(sections: Section[], screening: boolean) {
  if (!screening) return sections;
  return classifySections(sections).map(({ section, role }) =>
    role !== "finding" || section.level <= 2
      ? section
      : SCREEN_TITLES.some((t) => t === section.heading)
        ? { ...section, screen: true as const }
        : { ...section, register: true as const },
  );
}

export function runModels(snapshot: Snapshot, key: string, run: PublishedRun) {
  return snapshot.workspace.models.filter(
    (model) =>
      model.issuerKey === run.issuerKey &&
      (model.runId === run.folder ||
        model.runFolder === run.folder ||
        model.sources.some((source) => source.run === key)),
  );
}

export const reportPath = (folder: string) => `/report/${encodeURIComponent(folder)}`;

export function runPathway(run: Pick<PublishedRun, "pathway">, catalogue?: CatalogueRun) {
  return run.pathway ? pathwayName(run.pathway) : catalogue?.title || "";
}

export function runTiming({ asOf, period = "" }: Pick<PublishedRun, "asOf"> & { period?: string }) {
  const date = asOf ? `As of ${periodLabel(asOf, { kind: "as-of" })}` : "";
  if (asOf && period === `As of ${asOfDate(asOf)}`) return date;
  if (/^As of\s/i.test(period))
    return period.replace(
      /^(As of\s+)(\d{4}-\d{2}-\d{2})\b/i,
      (_, prefix: string, iso: string) => `${prefix}${periodLabel(iso, { kind: "as-of" })}`,
    );
  return [date, period !== asOf ? periodLabel(period) : ""].filter(Boolean).join(" · ");
}

function comparisonPathways(prior: string, current: string, schema?: string) {
  // The /4 publication has checked case identity and custom module scope against the pinned runs.
  return (
    prior === current ||
    (schema === "cpos-changes/4" &&
      Boolean(prior) &&
      Boolean(current) &&
      prior !== "custom" &&
      current !== "custom")
  );
}

export function comparisonForRun(run: PublishedRun, runs: Record<string, PublishedRun>) {
  const change = run.changes;
  if (!change?.pack || change.problem) return change;
  const { prior, current } = change.pack;
  const matches = Object.values(runs).filter((candidate) => candidate.folder === prior?.run);
  const [earlier] = matches;
  if (
    prior &&
    current &&
    matches.length === 1 &&
    earlier &&
    run.issuerKey &&
    earlier.issuerKey === run.issuerKey &&
    earlier.folder !== run.folder &&
    earlier.asOf === prior.as_of &&
    earlier.pathway === prior.pathway &&
    run.pathway === current.pathway &&
    comparisonPathways(prior.pathway, current.pathway, change.pack.schema) &&
    run.asOf === current.as_of
  )
    return change;
  return {
    ...change,
    pack: null,
    problem: "The comparison does not match the listed issuer, dates and pathway.",
  };
}

const directionText = (text: string) =>
  text
    .replace(/[*_`]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    // Match the scorecard's case folds for its direction words, including ſ and ﬆ.
    .replace(/[^ı]+/gu, (part) => part.toLowerCase().toUpperCase().toLowerCase());
const UNPAIRED_SURROGATE = /[\uD800-\uDFFF]/u;

export function creditDirectionMarker(
  run: PublishedRun | null | undefined,
  runs: Record<string, PublishedRun> | null | undefined,
  cp2: { output?: Pick<Output, "sha256"> | null } | null | undefined,
  displayed: string | undefined,
  cp8: OutputEntry | undefined,
): { date: string; href: string } | undefined {
  if (!run || !runs) return;
  for (const folder in runs) {
    if (Object.hasOwn(runs, folder) && runs[folder] == null) return;
  }
  const change = comparisonForRun(run, runs);
  if (!change?.pack || change.problem) return;

  const record = change.verdicts?.credit_direction;
  // The publication type describes a valid record, but the snapshot is read from JSON.
  const earlier = record?.earlier as CreditDirectionSide | null | undefined;
  const current = record?.current as CreditDirectionSide | null | undefined;
  const source = record?.source;
  if (
    !record ||
    !["comparable", "not_comparable", "not_assessed"].includes(record.state) ||
    typeof earlier?.run !== "string" ||
    typeof earlier.as_of !== "string" ||
    typeof current?.run !== "string" ||
    typeof current.as_of !== "string" ||
    source?.module !== "CP-8" ||
    typeof source.sha256 !== "string" ||
    typeof source.line !== "number" ||
    !Number.isSafeInteger(source.line) ||
    source.line <= 0
  )
    return;
  if (record.state !== "comparable") return;

  const { prior, current: currentRun } = change.pack;
  if (
    earlier.run !== prior?.run ||
    earlier.as_of !== prior.as_of ||
    current.run !== run.folder ||
    current.as_of !== currentRun?.as_of
  )
    return;

  const assessment =
    typeof current.assessment === "string" ? directionText(current.assessment) : "";
  if (typeof earlier.assessment !== "string" || !directionText(earlier.assessment) || !assessment)
    return;
  const currentHash = current.source?.sha256;
  if (
    typeof currentHash !== "string" ||
    currentHash !== cp2?.output?.sha256 ||
    typeof displayed !== "string" ||
    assessment !== directionText(displayed)
  )
    return;

  const { line } = source;
  const output = cp8?.output as Output | null | undefined;
  if (
    !cp8?.selected ||
    output?.module !== "CP-8" ||
    output.parseError ||
    output.sha256 !== source.sha256 ||
    !/^[a-f\d]{64}$/i.test(source.sha256) ||
    typeof output.id !== "string" ||
    !output.id ||
    UNPAIRED_SURROGATE.test(output.id) ||
    UNPAIRED_SURROGATE.test(run.folder) ||
    !Array.isArray(cp8.sections) ||
    !cp8.sections.some((section) => sectionContainsLine(section, line))
  )
    return;

  return { date: earlier.as_of, href: evidencePath(run.folder, cp8, line) };
}

function comparableMeasure(measure: Measure, kind: string | undefined, unitsMatch: boolean) {
  return (
    kind === "comparable" &&
    unitsMatch &&
    measure.comparable !== "no" &&
    measure.prior?.value != null &&
    measure.current?.value != null
  );
}

function sameMeasurePeriod(measure: Measure) {
  return (
    measure.same_period === true ||
    Boolean(measure.prior?.period && measure.prior.period === measure.current?.period)
  );
}

function comparisonDifference(
  measure: Measure,
  comparable: boolean,
  samePeriod: boolean,
  purpose: "evidence" | "reader",
  context: NumberContext,
) {
  const missing = purpose === "evidence" ? "—" : "–";
  if (!comparable || measure.difference == null) return { revision: false, delta: missing };
  const difference = String(measure.difference);
  const sign = changeSign(difference);
  const revision = samePeriod && sign !== null && sign !== 0;
  if (purpose === "evidence") return { revision, delta: changeText(difference, measure.unit) };
  if (samePeriod) return { revision, delta: missing };
  const delta = changeText(difference, measure.current?.unit ?? measure.unit, {
    priorPeriod: measure.prior?.period,
    currentPeriod: measure.current?.period,
    priorValue: measure.prior?.value,
    context,
  });
  return { revision, delta: delta ?? missing };
}

export function comparisonRows(
  changes: PublishedChanges,
  purpose: "evidence" | "reader" = "evidence",
  context: NumberContext = "table",
) {
  const side = (item: Side | null | undefined) =>
    purpose === "reader"
      ? withUnit(item?.value, item?.unit, context) +
        (item?.value != null && item.period ? ` (${periodLabel(item.period)})` : "")
      : item?.value == null
        ? "Not stated"
        : withUnit(item.value, item.unit) + (item.period ? ` (${item.period})` : "");
  return (changes.pack?.measures ?? []).map((measure) => {
    const verdict = changes.verdicts?.measures?.[measure.key];
    const unitsMatch = (measure.prior?.unit ?? null) === (measure.current?.unit ?? null);
    const comparable = comparableMeasure(measure, verdict?.kind, unitsMatch);
    const samePeriod = sameMeasurePeriod(measure);
    const { revision, delta } = comparisonDifference(
      measure,
      comparable,
      samePeriod,
      purpose,
      context,
    );
    const reason = unitsMatch
      ? verdict?.reason || verdict?.label || measure.reason || "Comparability not judged"
      : "Reporting units differ.";
    return [
      measure.label,
      side(measure.prior),
      side(measure.current),
      delta,
      revision ? `${reason} · Same-period analysis change` : reason,
      verdict?.analysis_change ?? "",
    ];
  });
}

export const PASSAGES = [
  "Bottom line",
  "Key findings",
  "Contrary evidence and what would change the view",
  "Limitations",
];
const HIDDEN =
  /^(Request|Next module|Front matter)$|downstream owners|Consumer readiness|command sheet|Readiness for downstream use|Upstream re-anchor|method trace|Module status|QA validation|machine-readable|research brief|Workstream plan|Cross-Module Handoff/i;
const REGISTERS =
  /source assessment|confidence inputs|source context|period table|key located evidence|conflicts and duplicates|register|ledger/i;
const TOP_ROLE = { Sources: "sources", Calculations: "calculations", Gaps: "gaps" } as const;
const isTopRole = (heading: string): heading is keyof typeof TOP_ROLE =>
  Object.hasOwn(TOP_ROLE, heading);
const DRAWING = /^(Chart data|Map|Events): /;

function sectionRole(chain: string[], afterAppendix = false) {
  const first = chain[0] ?? "";
  const own = chain.at(-1) ?? "";
  if (chain.some((heading) => HIDDEN.test(heading))) return "hidden";
  if (isTopRole(first)) return TOP_ROLE[first];
  if (first !== "Findings") return "registers";
  if (chain.length === 2 && PASSAGES.includes(own)) return "passage";
  if (DRAWING.test(own)) return "drawing";
  if (
    own === "Reader summary" ||
    afterAppendix ||
    chain.some((heading) => /^Analytical appendix/.test(heading)) ||
    REGISTERS.test(own)
  )
    return "registers";
  return "finding";
}

// Match RBOT's heading-chain routing, including hidden descendants.
export function classifySections(sections: Section[]) {
  const stack: Section[] = [];
  // Real handoffs write each appendix register as a sibling heading after the appendix heading
  // (synthetic ones nest them); every table section after it at that level, until the next
  // top-level section, is part of the registers.
  let appendixLevel = 0;
  // A section after the appendix heading that holds module prose and no table is a reader
  // conclusion (an overall view, a decision), not a register; it stays a finding.
  const readerProse = ({ blocks }: Section) =>
    blocks.some((block) => block.type === "text" && !/^Basis:/.test(block.text.trim())) &&
    !blocks.some((block) => block.type === "table");
  return sections.map((section) => {
    while ((stack.at(-1)?.level ?? 0) >= section.level) stack.pop();
    stack.push(section);
    if (section.level <= 2 || section.level < appendixLevel) appendixLevel = 0;
    if (/^Analytical appendix/.test(section.heading)) appendixLevel = section.level;
    return {
      section,
      role: section.register
        ? "registers"
        : sectionRole(
            stack.filter((item) => item.level >= 2).map((item) => item.heading),
            appendixLevel > 0 && !readerProse(section),
          ),
    };
  });
}

export function passages(sections: Section[]) {
  return classifySections(sections)
    .filter(({ role }) => role === "passage")
    .map(({ section }) => section);
}

/** The heading of the first H3 under a handoff's `## Findings`; none without one. */
function firstFinding(sections: Section[]) {
  const start = sections.findIndex(({ level, heading }) => level === 2 && heading === "Findings");
  if (start < 0) return undefined;
  for (const section of sections.slice(start + 1)) {
    if (section.level <= 2) return undefined;
    if (section.level === 3) return section.heading;
  }
  return undefined;
}

/** A handoff the build could not read (`Shapes.isUnstructured` of the issuer library). */
const unstructured = (sections: Section[]) =>
  sections.length === 1 &&
  sections[0]?.level === 1 &&
  sections[0].heading === "Unstructured handoff";

/**
 * The labels Report history and the run frame give a run. "Earlier format" (ruling H7): any of its
 * handoffs, every saved output of every module, has a `## Findings` whose first H3 is not
 * `### Bottom line`; a handoff the page does not hold or the build could not read says nothing.
 * "Earlier methods" (Amendment 2026-11-11): the store lists methods changed since the run ran.
 */
export function runLabels(entries: OutputEntry[], run: Pick<PublishedRun, "methodChanges">) {
  const earlierFormat = entries.some(
    ({ sections }) =>
      sections.length > 0 && !unstructured(sections) && firstFinding(sections) !== "Bottom line",
  );
  return [
    ...(earlierFormat ? ["Earlier format"] : []),
    ...(run.methodChanges?.length ? ["Earlier methods"] : []),
  ];
}

export function blocked(entry: OutputEntry) {
  const first = classifySections(entry.sections).find(
    ({ section }) => section.level === 3 && section.blocks.length > 0,
  );
  if (first?.role !== "passage" || first.section.heading !== "Bottom line") {
    return entry.output.state?.established === false;
  }
  const text = first.section.blocks.find((block) => block.type === "text");
  return text !== undefined && readParagraph(text.text).body.startsWith("Not assessable:");
}

const DATA_MODULES = ["CP-0", "CP-PARSE", "CP-1", "CP-1C"];

// The reader passages a module's handoff lacks. An earlier-format handoff,
// with none of them, is not judged. `drawn` names the passages the page
// actually draws; without it a passage counts as present when its heading is.
export function missingPassages(entry: OutputEntry, drawn?: readonly string[]) {
  const written = passages(entry.sections).map((section) => section.heading);
  if (!written.length) return [];
  const present = drawn ?? written;
  const owed =
    blocked(entry) || DATA_MODULES.includes(entry.output.module) ? ["Bottom line"] : PASSAGES;
  return owed.filter((name) => !present.includes(name));
}

export function methodNote(text: string) {
  return (
    /^(?:Module status|Two method texts)\b|^Confidence is \d|qa_status|committee_status/i.test(
      text.trim(),
    ) || /\bSKILL\b/.test(text)
  );
}

// A bracket that is only evidence ids: the marker letters C, D, E, G, K, R, S followed by digits,
// widened to dotted and lettered ids ([E3.2], [E3a], [E1234]), plus dotted T register ids ([T4.4a],
// [T2E.3.r03]). Items may be joined by , ; / dashes, "and" or "or", and led by "see". Period,
// scenario and capital tokens (Q, H, FY, CY, P, an undotted T, CET1, AT1) are not markers and stay in
// prose; an item followed by a year ("[S1 2025]") is not an id list at all. A scenario id [S02]
// cannot be told from a source id [S12], so it moves to the basis with them.
const MARKER_ITEM = String.raw`(?:[CDEGKRS]\d+(?:\.[A-Za-z]?\d+)*[A-Za-z]?|T[A-Z0-9]{0,5}\.\d+(?:\.[A-Za-z]?\d+)*[A-Za-z]?)`;
const MARKER_JOIN = String.raw`(?:\s*[,;/–-]\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)`;
const MARKER_BRACKET = new RegExp(
  String.raw`^\[\s*(?:see\s+)?${MARKER_ITEM}(?:${MARKER_JOIN}${MARKER_ITEM})*\s*\]$`,
);
// "[see T2DS.6]" stays in the sentence: the overview reason reader rejects a "see"-cited register id
// (report/overview/reason.test.tsx), so it is not moved to the basis here.
const SEE_REGISTER = /^\[\s*see\s+[^\]]*\bT[A-Z0-9]{0,5}\.\d/;

export function readParagraph(text: string) {
  const lines = text.split("\n");
  // A typed lead is metadata. The paragraph and its Basis line remain at the source locator.
  if (/^\s*(?:(?:[-*]|\d+\.)\s+)?Lead: \S/.test(lines[0] ?? "") && lines[1]?.trim()) {
    lines.shift();
  }
  let lastContent = lines.length - 1;
  while (lastContent >= 0 && !lines[lastContent]?.trim()) lastContent -= 1;
  const match = lines[lastContent]?.match(/^ {0,3}Basis:\s?(.*)$/);
  const basis = match?.[1] ?? null;
  if (basis !== null) lines.splice(lastContent);
  const body = lines
    .join(" ")
    .replace(/^[-*] /, "")
    .trim();
  if (basis !== null) return { body, basis };
  const citations: string[] = [];
  const read = body.replace(
    /(?: ?(?:\[[^\]]*\]|【[^】]*】))+/g,
    (cluster: string, offset: number) => {
      const before = body.slice(0, offset);
      const after = body.slice(offset + cluster.length);
      const endsSentence =
        /^(?:\s*$|[.!?]+["')”’]*(?:\s|$))/.test(after) ||
        (/[.!?]["')”’]*\s?$/.test(before) && /^(?:\s|$)/.test(after));
      if (!endsSentence) return cluster;
      return cluster.replace(/ ?(\[[^\]]*\]|【[^】]*】)/g, (item: string, citation: string) => {
        if (
          !/CP-[A-Z0-9]+|\bpp?\.|\bpages?\b|†|^【/.test(citation) &&
          !(MARKER_BRACKET.test(citation) && !SEE_REGISTER.test(citation)) &&
          !containsReference(citation)
        )
          return item;
        citations.push(citation);
        return "";
      });
    },
  );
  return { body: read, basis: citations.length ? citations.join(" ") : null };
}

const FILE_REFERENCE = new RegExp(
  String.raw`(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:${FILE_EXTENSIONS})\b`,
  "i",
);
const LONG_HASH = /\b(?=[0-9a-f]*[a-f])[0-9a-f]{32,}\b/i;
// A drive, `file:` or other scheme written with one slash (`C:/x`, `file:/x`) is an address: a
// letter, a colon and a slash with no space. A share written with forward slashes is `//host/path`.
const PORTAL_HOST_PATTERN = String.raw`(?<![A-Za-z0-9])(?:creditsights\.com|levfininsights\.com|spglobal\.com|moodys\.com|fitchratings\.com|fitchsolutions\.com|bloomberg\.com|rbccm\.com|ny\.matrix\.ms\.com|morganstanley\.com|ubs\.com|bnpparibas\.com|marquee\.gs\.com|safelinks\.protection\.outlook\.com)(?::\d+)?(?:[/?#]\S*)?(?![A-Za-z0-9-])`;
const ADDRESS_REFERENCE = new RegExp(
  String.raw`(?:(?<![A-Za-z0-9+.-])(?:[0-9][A-Za-z0-9]*[+.-]|[+.-])*[a-z][a-z0-9+.-]*:\/\/|[a-z]:\/[^/\s]|(?<![A-Za-z0-9])www\.|(?<![A-Za-z0-9])(?:(?:javascript|vbscript|mailto|blob):\s*\S|data:\S)|${PORTAL_HOST_PATTERN}|(?:^|[\s(` +
    "`\"':])(?:(?:~|\\.{1,2})\\/\\S|\\/{1,2}[^\\s/]+\\/\\S|[a-z]:\\\\\\S|\\\\\\\\\\S))",
  "i",
);
const REGISTER_ID = /\bCP-[A-Z0-9]+-(?:GAP|MON|FACT|CALC|EVID|SRC|ASSUMPTION)-[A-Z0-9-]+\b/i;

// A gap id as the modules spell a gap, the report-wide id after the empty-set mark ("∅ G12",
// "∅ G12 n.m.", "∅ [G12]"), and a run code. A parenthesized id is an annotation unless its
// adjacent text names a group, instrument or mathematical quantity. An earlier "gap" in the
// clause cannot turn that label into a citation. A module code is not a reference here: a
// findings page draws it as the module's
// name (`readerText`, D-13 part 2), so it is not held back.
const GAP_ID = /∅\s*\[?G\d+\b/;
const RUN_CODE = /\b\d{8}-\d{6}-\d{2}\b/;
// A register, calculation or scenario id written inside a sentence ("CP-1C T4.10 EV/EBITDA",
// "(calculation R9)", "the Downside scenario S02"): machinery, drawn only in Evidence.
const REGISTER_CODE_IN_TEXT =
  /\bCP-[A-Z0-9]+ T[A-Z0-9]{0,4}\.\d+(?:\.\d+)?\b|\b[Cc]alculations? [KR]\d+\b|\bscenario S\d{2}\b/;
const NEWS_PACK_ID = /(?<![A-Za-z0-9])news_pack:(?:\s*[^\s,;|)\]]+)?/i;
const WEB_SOURCE_ID = /(?<![A-Za-z0-9])web-[0-9a-f]{6,}(?![A-Za-z0-9])/i;
const HTTP_URL = /(?<![A-Za-z0-9])https?:\/\/\S+/i;

function contextualMatch(
  text: string,
  pattern: RegExp,
  classify: (match: RegExpMatchArray, before: string, after: string) => boolean,
) {
  return [...text.matchAll(pattern)].some((match) => {
    const before = text.slice(0, match.index);
    const after = text.slice(match.index + match[0].length);
    return classify(match, before, after);
  });
}

function parenthesizedGap(text: string) {
  return contextualMatch(text, /\(G\d+\)/gi, (_match, before, after) => {
    const namedLabel =
      /(?:\bgroup of \p{L}+(?:-\p{L}+)?|\b(?:economies|currencies)|\b(?:series|class|gen|tranche)\s+[\w-]+(?:\s+[\w-]+)?)\s*$/iu.test(
        before,
      );
    const definedQuantity =
      /^\s*(?:=|equals?\b)/i.test(after) ||
      /(?:^|[,;:=]|\b(?:is|equals?))\s*\d+(?:\.\d+)?x\s*$/i.test(before);
    return !namedLabel && !definedQuantity;
  });
}

// Page locators have no page-number length limit. A word before "pp" and an uninterrupted
// count/duration phrase after it can continue a percentage-point quantity. Duration modifiers
// have no word-count limit, but punctuation ends that phrase; bare/parenthesized locators
// have no preceding quantity. Explicit locator cues take precedence. Word fragments, S&P and
// p.p. are excluded at the token boundary; a capital letter run straight into digits (P50, P90) is a
// percentile or a label, not a locator (a lowercase "p12" still is one); "front page 2025" is a headline, not a locator.
function pageCitation(text: string) {
  return contextualMatch(
    text,
    /(?<![\w&.-])(p|pg|pp|pages?)\.?\s*(:\s*)?(\d+)\b/gi,
    (match, before, after) => {
      const marker = match[1]?.toLowerCase();
      if (match[2] || /\b(?:see|at|on|as)\s*$/i.test(before)) return true;
      if (/^[a-z]+\d/i.test(match[0]) && match[1] !== marker) return false;
      if (marker === "pp") {
        if (/\d\s*$/.test(before)) return false;
        if (
          /\p{L}\s*$/u.test(before) &&
          /^\s+(?:\p{L}+(?:-\p{L}+)*\s+)*(?:days?|weeks?|months?|quarters?|years?)\b/iu.test(after)
        )
          return false;
      }
      return !(marker === "page" && /\bfront\s+$/i.test(before));
    },
  );
}

/**
 * What a cell says besides its sources: its sentences that cite none, in order. A cell that holds a
 * limitation and then a file reference keeps the limitation; the reference alone goes to Evidence.
 * Empty when every sentence cites.
 */
export function withoutReferences(text: string) {
  return text
    .split(/(?<=[.!?])(?<!\bpp?\.)\s+(?=[A-Z])/u)
    .filter((sentence) => !containsReference(sentence))
    .join(" ")
    .trim();
}

/**
 * A gap reason the store joined from several cells ("a; b; a; c"): each clause once, in the order
 * written, compared without regard to case. Nothing else is changed.
 */
export function eachClauseOnce(reason: string) {
  const seen = new Set<string>();
  return reason
    .split(/;\s+/u)
    .filter((clause) => {
      const key = clause.trim().toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .join("; ");
}

export function containsReference(text: string) {
  return (
    FILE_REFERENCE.test(text) ||
    ADDRESS_REFERENCE.test(text) ||
    HTTP_URL.test(text) ||
    NEWS_PACK_ID.test(text) ||
    WEB_SOURCE_ID.test(text) ||
    LONG_HASH.test(text) ||
    REGISTER_ID.test(text) ||
    GAP_ID.test(text) ||
    parenthesizedGap(text) ||
    REGISTER_CODE_IN_TEXT.test(text) ||
    pageCitation(text) ||
    RUN_CODE.test(text)
  );
}

// A column is hidden only when written for another module (a consumer, a next or downstream module,
// downstream use); a module's own analysis, such as its escalation consequence, is drawn. "Downstream
// module affected" is the module's own when every cell states an effect "Within this analysis".
const INTERMODULE =
  /^(?:supplied handoff|use in this module|effect on this module|consumer|downstream module|receiving module|responsible module|command|required consumer action|next commands?|next modules?|downstream consumers?|downstream handoff impact|downstream owners|affected consumers|affected modules|downstream use|consumer module id)$|^consequence for cp-/;
// "Evidence" and "Source / Limitation" columns carry either source references or the module's
// own qualification; with rows to judge, they are hidden only when the cells are references.
const MIXED_COLUMN = /^(?:evidence|sources?\s*\/\s*limitation)$/;
const SOURCE_COLUMN =
  /\bids?$|^linked pathway row$|^(?:(?:sources?|evidence)(?:\s*\/\s*(?:clause|limitation)|\s+(?:trace|locator|register|document|file|sha|hash|page|reference|ref|link)s?)?|sha256|source document name|source and basis|basis and source|source\(s\)|source row\/section\/quote|sha256 hash|where found)$|\b(?:hash(?:es)?|sha|sha256|locators?|citations?|file ?names?)\b/;

export function displayColumns(headers: string[], evidence: boolean, rows: Row[] = []) {
  return headers.flatMap((text, index) => {
    const header = text.trim().toLowerCase().replaceAll(/[-_]/g, " ").replace(/\s+/g, " ");
    if (INTERMODULE.test(header)) return [];
    const populated = rows.map((row) => row.cells[index]?.trim() ?? "").filter(Boolean);
    if (
      /^downstream modules? affected$/.test(header) &&
      !(populated.length && populated.every((cell) => /^within this analysis\b/i.test(cell)))
    )
      return [];
    const ambiguousId =
      /^(?:references?|ref\.?|code)$/.test(header) &&
      populated.length > 0 &&
      populated.filter(containsReference).length * 2 >= populated.length;
    // "Evidence" is the module's own text only beside a separate Source column; alone it names
    // the source.
    const separateSource = headers.some((other) => /^sources?$/i.test(other.trim()));
    const mixed =
      MIXED_COLUMN.test(header) &&
      (header !== "evidence" || separateSource) &&
      populated.length > 0 &&
      populated.filter(containsReference).length * 2 < populated.length;
    if (evidence || mixed) return [index];
    return !SOURCE_COLUMN.test(header) && !ambiguousId ? [index] : [];
  });
}

export function publishedHref(href: string | null | undefined, folder: string) {
  if (!href?.startsWith("downloads/")) return null;
  const parts = href.split("/");
  try {
    const decoded = parts.map((part) => decodeURIComponent(part));
    if (
      decoded[1] !== folder ||
      decoded.length < 3 ||
      decoded.some(
        (part) => !part || part === "." || part === ".." || /[/\\?#\u0000-\u001f]/.test(part),
      )
    )
      return null;
    return `/library/${decoded.map(encodeURIComponent).join("/")}`;
  } catch {
    return null;
  }
}

export function evidenceToken(entry: { output: Pick<Output, "id" | "sha256"> }, line?: number) {
  const { id, sha256 } = entry.output;
  return `${encodeURIComponent(id)}~${sha256}${line === undefined ? "" : `-${String(line)}`}`;
}

export function sectionContainsLine(section: Section | null | undefined, line: number) {
  const blocks = section?.blocks as (Block | null)[] | undefined;
  return (
    section?.line === line ||
    (Array.isArray(blocks) &&
      blocks.some(
        (block) =>
          block?.line === line ||
          (block?.type === "table" &&
            Array.isArray(block.rows) &&
            (block.rows as (Row | null)[]).some((row) => row?.line === line)),
      ))
  );
}

export function resolveEvidenceLocation(entries: OutputEntry[], token: string) {
  const delimiter = token.lastIndexOf("~");
  if (delimiter <= 0) return null;
  let id: string;
  try {
    id = decodeURIComponent(token.slice(0, delimiter));
  } catch {
    return null;
  }
  const match = /^([a-f\d]{64})(?:-(\d+))?$/i.exec(token.slice(delimiter + 1));
  if (!match) return null;
  const matches: { entry: OutputEntry; index: number }[] = [];
  entries.forEach((entry, index) => {
    if (entry.output.id === id && entry.output.sha256.toLowerCase() === match[1]?.toLowerCase())
      matches.push({ entry, index });
  });
  if (matches.length !== 1) return null;
  const matchEntry = matches[0];
  if (!matchEntry) return null;
  const { entry, index } = matchEntry;
  const line = match[2] === undefined ? undefined : Number(match[2]);
  if (line !== undefined && (!Number.isSafeInteger(line) || line <= 0)) return null;
  if (line !== undefined && !entry.sections.some((section) => sectionContainsLine(section, line)))
    return null;
  return { entry, index, line };
}

export const evidencePath = (id: string, entry: OutputEntry, line?: number) =>
  `/report/${encodeURIComponent(id)}#evidence/${evidenceToken(entry, line)}`;

export const evidenceHref = (id: string, token: string) =>
  `/report/${encodeURIComponent(id)}#evidence/${token}`;
