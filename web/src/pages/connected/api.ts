export type Mode = "synthetic" | "live";

export type Context = {
  [key: string]: unknown;
  run: {
    as_of: string;
    run_type?: string;
    cutoff?: string;
    pathway: string;
    case_kind: string;
    reporting_currency?: string;
    current_period?: string;
    prior_period?: string;
  };
  identity: {
    issuer_name: string;
    issuer_id: string;
    issue_classification?: string;
    borrower_name?: string;
    parent_name?: string;
    guarantors?: string[];
    aliases?: string[];
    listed_equity?: boolean;
    ticker?: string;
    sector?: string;
    sector_l1?: string;
    sector_l2?: string;
    country?: string;
    /** Legacy: a run that names sponsors sends `""` here and the names in `sponsors`. */
    sponsor?: string;
    sponsors?: string[];
    bloomberg_ticker?: string;
    loan_ids?: LoanId[];
  };
  attachments?: {
    legal_documents: string;
    management_bridge: boolean;
    portfolio_workbook: boolean;
    prior_case: boolean;
  };
};
/** One RV Book loan as written: either id may be empty, never both. */
export type LoanId = { bloomberg_id: string; figi: string };
export type RunAccess = { can_prepare: boolean; analyst_name: string | null };
const PRIVATE_RUN_CONTEXT_FIELDS = new Set([
  "account",
  "account_id",
  "accountId",
  "copilot_models",
  "profile_id",
  "profile_type",
  "profileType",
  "role",
  "run_access",
]);

export type DocumentRecord = {
  source: string;
  kind: string;
  period_end?: string;
  executed?: boolean;
  signal?: string;
};
type Ignored = { source: string; reason: string } | string;
export type SectorRvReadiness = {
  refresh_configured: boolean;
  workbooks: {
    source_name: string;
    classification: "replay_fixture" | "formula_bearing";
    observation_dates: string[];
  }[];
};
export type Reading = {
  error: string;
  documents: DocumentRecord[];
  ignored: Ignored[];
  sector_rv?: SectorRvReadiness;
  /** Sources from which no printable text was read; absent on an older service (none). */
  unread?: string[];
};
export type Answers = {
  context: Context;
  modules: string[];
  max_turns: number;
  level: string;
  model: string;
  effort: string;
  submitted_by: string;
  newest_document_date?: string;
};
export type PriorInputs = {
  issuer_id: string;
  issuer_name: string;
  context: Context | null;
  files: { name: string; size: number }[];
  level: string;
  modules: string[];
  max_turns: number;
  error?: string;
};
export type ReadinessItem = {
  id: string;
  scope: string;
  outcome: string;
  reason: string;
  fix?: string;
  counted?: boolean;
  inherited_from?: string[];
};
/**
 * A custom run's estimate as the service computes it (`run_start.submissions._custom_estimate`):
 * each module's figure to the cent, the sum, the hold and the cap the run launches at.
 */
export type CustomEstimate = {
  rows: {
    module: string;
    name: string;
    usd: string;
    measured: boolean;
    /** Why the launcher added the module; null for one the analyst chose. */
    added: string | null;
    modules_page_only: boolean;
    /** Selected phases, in the method order the launcher will send. */
    phases?: { name: string; added: string | null }[];
  }[];
  sum: string;
  hold: string;
  cap: string;
  label: string;
};
export type HostSearchSummary = {
  provider: "brave" | "tavily" | null;
  provider_label: string | null;
  provider_status: "configured" | "unconfigured" | "unsupported";
  case_kind: "public" | "private";
  destinations: string[];
  signal_archive: boolean;
};
export type Summary = Reading & {
  digest: string;
  /** A preset's table cap; a custom run's is the launcher's own, equal to `estimate.cap`. Absent
   * for an account that may not see costs. */
  cap?: string;
  /** Present for a custom run only, and never for an account that may not see costs. */
  estimate?: CustomEstimate;
  modules: string[];
  items: ReadinessItem[];
  omitted: string[];
  /** The reader-facing title of each id in `omitted`; absent from an older service. */
  omitted_titles?: string[];
  changes: string;
  lookup?: string[];
  web_search?: boolean;
  /** The research module will have the lookup tools; absent from an older service. */
  web_lookup?: boolean;
  /** Reader-facing host-controlled research external-search disclosure; absent on older services. */
  copilot_search?: string;
  /** Structured host-controlled external-search disclosure; absent on older services. */
  host_search?: HostSearchSummary;
  /** Seat support for the exact reviewed pair. */
  copilot_verified?: boolean;
  /** Why this reviewed draft cannot launch in the local walkthrough service. */
  synthetic_blocker?: string;
  prior?: { id: string; as_of: string; pathway: string } | null;
  /** Every earlier run compared, the immediate prior included; absent from an older service. */
  prior_history?: { id: string; as_of: string; pathway: string }[];
  /** Eligible earlier runs too old for the comparison window; sent with `prior_history`. */
  overflow_count?: number;
  model: string;
  effort: string;
  /** Server-authoritative analyst name for a signed-in summary; absent in off mode. */
  submitted_by?: string;
  /** The comparison portfolio this summary covers; absent when the run has none. */
  reference_portfolio?: ReferencePortfolio;
  /** The files fetched from the SEC that the submission still holds as fetched; absent from an
   * older service. */
  public_sources?: (PublicOrigin & { name: string })[];
};
/**
 * A comparison portfolio as the service read it: a reference portfolio the analyst supplies for
 * one run, beside the standing three. It is not the fund's Portfolio workbook and not a document
 * the run reads.
 */
export type ReferencePortfolio = {
  name: string;
  /** The date the files state; null when they state none. */
  as_of: string | null;
  positions: number;
  /** Positions with no price or market value. */
  unpriced: number;
  limits: number;
  /** The fields the holdings supplied and did not, in the service's words. */
  found: string[];
  not_found: string[];
  findings: string[];
};
type ReferenceReading = {
  name: string;
  holds: string;
  files: string[];
  portfolio: ReferencePortfolio | null;
  /** Why the files are not a portfolio, as a sentence; "" when they are, or there are none. */
  error: string;
};
/**
 * A standing reference portfolio as the service holds it: the CLO portfolio and the two index
 * funds every report is read against. `key` names it in requests and is never shown.
 */
export type StandingPortfolio = {
  key: string;
  name: string;
  /** The stored set's date, time stored and positions; null when none is stored. */
  as_of: string | null;
  stored_at: string | null;
  positions: number | null;
  /** The last fetch that failed since the stored set was stored, as a sentence. */
  failure: { message: string; at: string } | null;
  /** Why the stored set cannot be read, as a sentence. */
  error: string | null;
  /** The service fetches this portfolio's holdings file (the two index funds). */
  fetchable: boolean;
};
export type StandingListing = { portfolios: StandingPortfolio[] };
/** What one "fetch latest" did; `as_of` is the stored set's after it, `file_as_of` the file's. */
export type StandingFetch = {
  outcome: "stored" | "kept" | "failed";
  as_of: string | null;
  file_as_of: string | null;
  /** A sentence when the file was kept out, the fetch failed, or a stored file is stale. */
  message: string | null;
  /** The columns the fetched file has that the stored set's had not, and the reverse. */
  columns_gained: string[];
  columns_lost: string[];
};

// Held to `deploy_workflow.inbox.runs.Status` and `deploy_workflow.run_events.ModuleState` by
// tests/test_react_frontend.py: the service sends these words and no others.
export type RunStatus =
  "queued" | "running" | "finished" | "failed" | "capped" | "rejected" | "interrupted";
/** A module's (or the Report's) state; "stopped": the run stopped while it ran. */
export type ConnectedModuleState = "waiting" | "running" | "done" | "stopped";
export type RunEvent = {
  at: string;
  kind:
    | "module_started"
    | "module_accepted"
    | "draft_rejected"
    | "delivery_started"
    | "delivered"
    | "stopped"
    | "changes_not_produced"
    | "model_not_published";
  module?: string;
};
export type ConnectedRun = {
  id: string;
  status: RunStatus;
  reason: string;
  issuer_name: string;
  as_of: string;
  pathway: string;
  modules: [string, ConnectedModuleState][];
  stalled?: boolean;
  started_at?: string;
  ended_at?: string;
  submitted_by?: string;
  claimed_at?: string;
  observed_at: string;
  execution?: "host-session" | "retained-response-replay" | "synthetic" | "live-provider" | null;
  cap: string | null;
  spent: string | null;
  settled_spent?: string | null;
  held?: string | null;
  /** Why the service holds this run (Run activity's `held` note): sent while it is queued, or
   * kept "running" after its log ended (a library that could not be rebuilt); else "". Absent
   * from an older service. */
  held_reason?: string;
  /** The recorded cause of the engine's last stop; absent from an older service. */
  stopped_by?: string;
  /** The recorded analytical cause, or null for an authoritative stop without one. */
  stopped_module?: string | null;
  /** Exact non-ready items in the approved summary; null/absent for historical records. */
  approved_summary_limits?: ReadinessItem[] | null;
  /** Existing accepted-response records, not a claim about paid calls or analytical completion. */
  module_outputs?:
    | {
        module: string;
        assessment: "not-assessable" | "delivered-with-gaps" | "readable" | null;
        provenance: "retained-response" | "new-response" | null;
        response_sha256: string | null;
      }[]
    | null;
  /** Membership in the current admitted publication; no admission timestamp is inferred. */
  library_admission?: "listed" | "not-listed" | null;
  events: RunEvent[] | null;
};

export type LiveRun = Pick<
  ConnectedRun,
  "id" | "issuer_name" | "pathway" | "reason" | "modules"
> & {
  status: "running" | "queued";
  submitted_by: string;
  started_at: string;
  name_differs: boolean;
  stalled: boolean;
  /** How many source files the run lists; their names are audit material and are not sent. */
  files: number;
};
/** A run that stopped without a report; its spend, folder and file names are not sent. */
export type EndedRun = Pick<ConnectedRun, "id" | "issuer_name" | "pathway" | "reason"> & {
  status: "failed" | "capped" | "rejected" | "interrupted";
  ended_at: string;
  submitted_by: string;
};
export type Activity = {
  updated: string;
  held: string;
  runs: LiveRun[];
  ended?: EndedRun[];
  /** All runs that ended without a report; `ended` holds only the latest. */
  ended_total?: number;
  /** Run records the service could not read; they are not in `runs` or `ended`. */
  unreadable?: number;
};

type ReportEntry = {
  id: string;
  issuer: string;
  asOf: string;
  pathway: string;
  /** Designated published outputs explicitly marked not assessable; absent in older replies. */
  not_assessable?: string[];
  /** Designated published outputs delivered with chart gaps or Restricted/Draft Only status. */
  delivered_with_gaps?: string[];
};
export class RequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export async function request<T>(
  path: string,
  init?: RequestInit,
  allowWarning = false,
): Promise<T> {
  const response = await fetch(path, { cache: "no-store", ...init });
  const body: unknown = await response.json().catch(() => null);
  if (
    body !== null &&
    typeof body === "object" &&
    "error" in body &&
    typeof body.error === "string" &&
    body.error &&
    (!allowWarning || !response.ok)
  ) {
    throw new RequestError(body.error, response.status);
  }
  if (!response.ok || body === null) {
    throw new RequestError(
      `The service could not complete this request (${String(response.status)}).`,
      response.status,
    );
  }
  return body as T;
}

// The one place a 401 on a connected page's data request is noticed. Pages read through `request`,
// `requestAhead` and plain `fetch`, so the notice is taken from `fetch` itself: every GET of
// `/connected/` or `/api/` that answers 401 ends the session for the whole app, once, here.
let sessionEnded = false;
let sessionLocal = false;
const sessionListeners = new Set<() => void>();
const tell = () => {
  sessionListeners.forEach((listener) => {
    listener();
  });
};

export const sessionEndedStore = {
  subscribe: (listener: () => void) => {
    sessionListeners.add(listener);
    return () => {
      sessionListeners.delete(listener);
    };
  },
  snapshot: () => sessionEnded,
  /** Local work-PC mode, as the service's 401 body says (`mode: "local"`): no sign-in page there. */
  local: () => sessionLocal,
  /** The session is valid again (an account read succeeded), or a test starts clean. */
  reset: () => {
    if (!sessionEnded) return;
    sessionEnded = false;
    sessionLocal = false;
    tell();
  },
};

function isConnectedRead(input: RequestInfo | URL, init?: RequestInit) {
  const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
  if (method !== "GET") return false;
  const href = input instanceof Request ? input.url : String(input);
  const { pathname, origin } = new URL(href, window.location.href);
  if (origin !== window.location.origin) return false;
  return (
    pathname.startsWith("/connected/") ||
    pathname.startsWith("/api/") ||
    pathname === "/signal/api/snapshot"
  );
}

async function isLocalRefusal(response: Response) {
  try {
    const body: unknown = await response.clone().json();
    return typeof body === "object" && body !== null && "mode" in body && body.mode === "local";
  } catch (failure) {
    // A 401 that is not JSON names no mode: the standard card shows. Logged, not hidden.
    console.warn("A 401 reply had no readable body to name the sign-in mode", failure);
    return false;
  }
}

const watchedFetch = Symbol("sessionWatchedFetch");

/** Wraps `fetch` once so a 401 on a connected data read is reported to `sessionEndedStore`. */
export function watchSessionEnd() {
  const inner = globalThis.fetch;
  if ((inner as unknown as Record<symbol, boolean>)[watchedFetch]) return;
  const watched: typeof fetch = async (input, init) => {
    const response = await inner(input, init);
    if (response.status === 401 && isConnectedRead(input, init)) {
      // The flag is set before the await so a concurrent 401 cannot start a second ending;
      // `sessionLocal` is only ever upgraded to true by a later reply, never reset.
      const first = !sessionEnded;
      sessionEnded = true;
      const local = await isLocalRefusal(response);
      if (local) sessionLocal = true;
      if (first || local) tell();
    }
    return response;
  };
  (watched as unknown as Record<symbol, boolean>)[watchedFetch] = true;
  globalThis.fetch = watched;
}

export function postJson(payload: unknown): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
}

const submission = (id: string) => `/api/submissions/${encodeURIComponent(id)}`;

function readRunAccess(value: unknown): RunAccess {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new RequestError("Run access could not be read.", 502);
  const access = value as Record<string, unknown>;
  if (
    typeof access.can_prepare !== "boolean" ||
    !(access.analyst_name === null || typeof access.analyst_name === "string") ||
    (typeof access.analyst_name === "string" && access.analyst_name.trim() === "")
  ) {
    throw new RequestError("Run access could not be read.", 502);
  }
  return { can_prepare: access.can_prepare, analyst_name: access.analyst_name };
}

/** Keeps auth and run-option projections out of the issuer context submitted for analysis. */
export function issuerContext(value: Context): Context {
  return Object.fromEntries(
    Object.entries(value).filter(([key]) => !PRIVATE_RUN_CONTEXT_FIELDS.has(key)),
  ) as Context;
}

/** The owner's BICS level 1 / level 2 list as served; never part of the posted context. */
export type BicsList = { l1: string[]; l2ByL1: Record<string, string[]> };

/** How long a pathway usually takes (whole minutes, null below five finished runs) and how deep
 * it is (1 to 5). Neither is a cost, so every role reads them. */
export type PathwayProfile = { typical_minutes: number | null; depth: number };

function readProfiles(value: unknown): Record<string, PathwayProfile> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return {};
  return Object.fromEntries(
    Object.entries(value).flatMap(([pathway, profile]): [string, PathwayProfile][] => {
      if (!Object.hasOwn(PATHWAYS, pathway) || typeof profile !== "object" || profile === null)
        return [];
      const { typical_minutes: minutes, depth } = profile as Record<string, unknown>;
      return Number.isInteger(depth) &&
        (depth as number) >= 1 &&
        (depth as number) <= 5 &&
        (minutes === null || (Number.isInteger(minutes) && (minutes as number) > 0))
        ? [[pathway, { typical_minutes: minutes as number | null, depth: depth as number }]]
        : [];
    }),
  );
}

export async function getContext(signal: AbortSignal, signIn = false) {
  const {
    submission_caps_usd: amounts,
    pathway_profiles: profiles,
    copilot_models: copilotModels,
    run_access: access,
    bics,
    ...receivedTemplate
  } = await request<
    Context & {
      submission_caps_usd?: Record<string, string>;
      pathway_profiles?: unknown;
      copilot_models?: Record<string, string[]>;
      run_access?: unknown;
      bics?: BicsList;
    }
  >("/connected/context", { signal });
  const template = Object.fromEntries(
    Object.entries(receivedTemplate).filter(([key]) => !PRIVATE_RUN_CONTEXT_FIELDS.has(key)),
  ) as Context;
  const caps = Object.fromEntries(
    Object.entries(amounts ?? {}).filter(
      ([pathway, amount]) =>
        Object.hasOwn(PATHWAYS, pathway) &&
        typeof amount === "string" &&
        /^\d+(?:\.\d+)?$/.test(amount) &&
        Number.isFinite(Number(amount)) &&
        Number(amount) > 0,
    ),
  );
  return {
    template,
    copilotModels,
    caps,
    // The reply carries the caps for an Admin (and with sign-in off) and no such key otherwise.
    showCosts: amounts !== undefined,
    profiles: readProfiles(profiles),
    bics,
    ...(signIn ? { runAccess: readRunAccess(access) } : {}),
  };
}
export const createSubmission = () =>
  request<{ id: string }>("/api/submissions", { method: "POST" });
const filePath = (id: string, name: string) =>
  `${submission(id)}/files?name=${encodeURIComponent(name)}`;
export const upload = (id: string, file: File, name = file.name) =>
  request<{ name: string }>(filePath(id, name), {
    method: "POST",
    body: file,
  });
export const removeDocument = (id: string, name: string) =>
  request<{ name: string }>(filePath(id, name), { method: "DELETE" });
export const getPriorInputs = (run: string) =>
  request<PriorInputs>(`/api/runs/${encodeURIComponent(run)}/inputs`, undefined, true);
export const getLatestIssuerRun = (issuer: string) =>
  request<{
    latest_run: string;
    runs: number;
    latest_as_of: string;
    issuer_name?: string;
    completed_as_of_dates?: string[];
  }>(`/api/issuers/${encodeURIComponent(issuer)}`);
/** Copies the earlier run's files; `leaveOut` names files not to copy (sent only when not empty).
 * `same_content` maps an earlier file the service did not copy to the upload with its bytes. */
export const carryDocuments = (id: string, run: string, leaveOut: string[] = []) =>
  request<{ carried: string[]; kept: string[]; same_content?: Record<string, string> }>(
    `${submission(id)}/carry`,
    postJson(leaveOut.length > 0 ? { run, leave_out: leaveOut } : { run }),
  );
export const getReading = (id: string) => request<Reading>(`${submission(id)}/reading`);
const referencePortfolio = (id: string) => `${submission(id)}/reference-portfolio`;
export const uploadReferenceFile = (id: string, file: File) =>
  request<{ name: string }>(
    `${referencePortfolio(id)}/files?name=${encodeURIComponent(file.name)}`,
    { method: "POST", body: file },
  );
/** Names the uploaded comparison portfolio; the answer says what was read, or why it was not. */
export const nameReferencePortfolio = (id: string, name: string, holds: string) =>
  request<ReferenceReading>(referencePortfolio(id), postJson({ name, holds }), true);
export const removeReferencePortfolio = (id: string) =>
  request<{ removed: boolean }>(referencePortfolio(id), { method: "DELETE" });
/** The standing portfolios' own routes: never part of a run's requests or its answers. */
const STANDING_PORTFOLIOS = "/api/reference-portfolios";
const standingPortfolio = (key: string) => `${STANDING_PORTFOLIOS}/${encodeURIComponent(key)}`;
export const getStandingPortfolios = (signal?: AbortSignal) =>
  request<StandingListing>(STANDING_PORTFOLIOS, { signal });
/** One fetch of an index fund's holdings; answers what it did and the listing after it. */
export const refreshStandingPortfolio = (key: string) =>
  request<StandingFetch & StandingListing>(`${standingPortfolio(key)}/refresh`, {
    method: "POST",
  });
export const clearStandingFiles = (key: string) =>
  request<{ cleared: boolean }>(`${standingPortfolio(key)}/files`, { method: "DELETE" });
export const uploadStandingFile = (key: string, file: File) =>
  request<{ name: string }>(
    `${standingPortfolio(key)}/files?name=${encodeURIComponent(file.name)}`,
    { method: "POST", body: file },
  );
/** Reads the files sent for a standing portfolio and stores them as its holdings. */
export const storeStandingFiles = (key: string) =>
  request<StandingListing & { portfolio: ReferencePortfolio }>(standingPortfolio(key), {
    method: "POST",
  });
/** Whether SEC filings can be fetched here, and the sentence that says so. */
export type PublicStatus = { available: boolean; message: string };
export type PublicMatch = { cik: string; ticker: string; name: string };
/** One of a registrant's filings, as the service lists it up to the as-of date. */
export type PublicFiling = {
  accession: string;
  form: string;
  filed: string;
  period: string;
  items: string[];
  document: string;
  description: string;
  /** An 8-K with item 2.02: the file wanted is its earnings release (EX-99.1). */
  release: boolean;
  /** A filing that may carry debt documents (EX-4, EX-10). */
  agreements: boolean;
  preselected: boolean;
};
export type PublicFilings = {
  cik: string;
  name: string;
  tickers: string[];
  as_of: string;
  /** Filings after the as-of date, not offered. */
  later: number;
  /** Filings by the as-of date beyond the rows listed. */
  more: number;
  /** Suggested filings listed although older than the newest rows; absent when there are none. */
  kept_older?: number;
  rows: PublicFiling[];
};
export type PublicDocument = {
  document: string;
  type: string;
  description: string;
  size: number | null;
  release: boolean;
  debt: boolean;
};
export type PublicDocuments = {
  accession: string;
  form: string;
  filed: string;
  documents: PublicDocument[];
};
/** Where a fetched file came from; `sha256` is the fetched bytes' (an HTML filing's Evidence row
 * holds its text's hash). */
export type PublicOrigin = {
  sha256: string;
  provider: string;
  url: string;
  accession: string;
  form: string;
  filed: string;
  documentType: string;
  fetchedAt: string;
};
/** Where a file Credit OS wrote from publishers' answers came from (Reference rates, GLEIF). */
type WrittenOrigin = {
  kind: "written";
  sha256: string;
  provider: string;
  asOf: string;
  title: string;
  fetchedAt: string;
  answers: { url: string; sha256: string; fetchedAt: string }[];
};
export type SourceOrigin = PublicOrigin | WrittenOrigin;
export type PublicAsk = { cik: string; accession: string; document: string; as_of: string };
const PUBLIC_FILINGS = "/api/public-filings";
const query = (values: Record<string, string>) => new URLSearchParams(values).toString();
export const getPublicStatus = (signal?: AbortSignal) =>
  request<PublicStatus>(`${PUBLIC_FILINGS}/status`, { signal });
export const searchPublicFilers = (text: string) =>
  request<{ matches: PublicMatch[] }>(`${PUBLIC_FILINGS}/search?${query({ q: text })}`);
export const getPublicFilings = (cik: string, asOf: string) =>
  request<PublicFilings>(`${PUBLIC_FILINGS}/filings?${query({ cik, as_of: asOf })}`);
export const getPublicDocuments = (cik: string, accession: string, asOf: string) =>
  request<PublicDocuments>(`${PUBLIC_FILINGS}/documents?${query({ cik, accession, as_of: asOf })}`);
/** Fetches one document of a listed filing into the submission: its stored name and origin. */
export const fetchPublicDocument = (id: string, ask: PublicAsk) =>
  request<{ name: string; origin: PublicOrigin }>(
    `${submission(id)}/public-filings`,
    postJson(ask),
  );

export type NewsPackLookback = "3M" | "6M" | "1Y" | "2Y" | "since_prior_run";

export type NewsPackPreviewItem = {
  item_id: string;
  story_id: number;
  source_id: number;
  source_name: string;
  source_kind: string;
  published_at: string;
  title: string;
  summary: string;
  display_only_url: string | null;
  ai_permitted: boolean;
  shared_excerpt_permitted?: boolean;
  used_excerpt: boolean;
  selected: boolean;
};

export type NewsPackRunLocalItem = {
  item_id: string;
  filename: string;
  sha256: string;
  sender_domain?: string;
  date_utc: string;
  subject: string;
  summary: string;
};

export type NewsPackState = {
  signal_db_available: boolean;
  signal_db_warning: string | null;
  window_label: string;
  window_from: string;
  window_to: string;
  window_disclosure?: string;
  lookback_preset: NewsPackLookback;
  as_of: string;
  items: NewsPackPreviewItem[];
  deselected_item_ids: string[];
  run_local_attachments: NewsPackRunLocalItem[];
  folder_digest?: string;
};

export type NewsPackPreviewRequest = {
  issuer: {
    issuer_id: string;
    canonical_name: string;
    aliases: string[];
    tickers: string[];
    legal_borrower_names: string[];
  };
  as_of: string;
  lookback_preset: NewsPackLookback;
  prior_as_of?: string | null;
};

type NewsPackSelectionRequest = NewsPackPreviewRequest & { deselected_item_ids: string[] };

type NewsPackWireState = Omit<NewsPackState, "items" | "run_local_attachments"> & {
  items: (
    | NewsPackPreviewItem
    | (Omit<NewsPackPreviewItem, "item_id" | "selected"> & {
        id: string;
      })
  )[];
  run_local_attachments: (
    | NewsPackRunLocalItem
    | (Omit<NewsPackRunLocalItem, "item_id" | "sender_domain"> & { id: string })
  )[];
};

const newsPack = (id: string) => `${submission(id)}/news-pack`;

async function newsPackState(path: string, init: RequestInit): Promise<NewsPackState> {
  const state = await request<NewsPackWireState>(path, init);
  const deselected = new Set(state.deselected_item_ids);
  return {
    ...state,
    items: state.items.map((item) => {
      if ("item_id" in item) return item;
      // The sibling service admits public filing metadata without an AI entitlement.
      const selectable = item.ai_permitted || item.source_kind === "filing";
      return {
        ...item,
        item_id: item.id,
        selected: selectable && !deselected.has(item.id),
      };
    }),
    run_local_attachments: state.run_local_attachments.map((item) =>
      "item_id" in item ? item : { ...item, item_id: item.id },
    ),
  };
}

export const previewNewsPack = (
  id: string,
  payload: NewsPackPreviewRequest,
  signal?: AbortSignal,
) => newsPackState(`${newsPack(id)}/preview`, { ...postJson(payload), signal });

export const updateNewsPackSelection = (id: string, payload: NewsPackSelectionRequest) =>
  newsPackState(`${newsPack(id)}/selection`, postJson(payload));

export const uploadNewsPackRunLocal = (id: string, file: File) =>
  newsPackState(`${newsPack(id)}/run-local?name=${encodeURIComponent(file.name)}`, {
    method: "POST",
    body: file,
  });

export const deleteNewsPackRunLocal = (id: string, itemId: string) =>
  newsPackState(`${newsPack(id)}/run-local?id=${encodeURIComponent(itemId)}`, {
    method: "DELETE",
  });

/** An account that sees no cap sends no `X-Shown-Cap`: the service binds the cap itself. */
function postShownCap(payload: unknown, shownCap?: string): RequestInit {
  return {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(shownCap === undefined ? {} : { "X-Shown-Cap": shownCap }),
    },
    body: JSON.stringify(payload),
  };
}
export const getSummary = (id: string, answers: Answers, shownCap?: string) =>
  request<Summary>(`${submission(id)}/summary`, postShownCap(answers, shownCap));
export const submit = (id: string, answers: Answers, digest: string, shownCap?: string) =>
  request<{ run: string }>(`${submission(id)}/submit`, postShownCap({ answers, digest }, shownCap));
/** A 200 reply is the documented shape: `runs` a list of rows each with a `modules` list, and
 * `ended`, when sent, a list. Anything else is a failed read for every page that reads it. */
export function isActivity(value: unknown): value is Activity {
  if (typeof value !== "object" || value === null) return false;
  const { runs, ended } = value as { runs?: unknown; ended?: unknown };
  return (
    Array.isArray(runs) &&
    runs.every(
      (row) =>
        typeof row === "object" &&
        row !== null &&
        Array.isArray((row as { modules?: unknown }).modules),
    ) &&
    (ended === undefined || ended === null || Array.isArray(ended))
  );
}

export async function getActivity(signal: AbortSignal) {
  const activity = await request<unknown>("/connected/activity", { signal });
  if (!isActivity(activity)) throw new RequestError("Run activity could not be read.", 502);
  return activity;
}
export const getRun = (id: string, signal: AbortSignal) =>
  request<ConnectedRun>(`/connected/activity/${encodeURIComponent(id)}`, { signal });
export const getReport = (id: string, signal: AbortSignal) =>
  request<ReportEntry>(`/connected/report/${encodeURIComponent(id)}`, { signal });

export function issuerSlug(name: string) {
  return name
    .normalize("NFKD")
    .toLowerCase()
    .replace(/\p{Mark}/gu, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");
}

export const PATHWAYS: Readonly<Record<string, { label: string; modules: string[] }>> = {
  lite_credit_assessment: {
    label: "Lite credit assessment",
    // Owner, 2026-11-25: every credit assessment runs all of layer 1 (CP-1, 1A, 1B, 1C, 1D), and
    // Lite runs CP-DR too, so CP-1C has its public peers.
    modules: [
      "CP-0",
      "CP-1",
      "CP-1A",
      "CP-1B",
      "CP-DR",
      "CP-NEWS",
      "CP-1C",
      "CP-1D",
      "CP-2",
      "CP-2A",
    ],
  },
  credit_snapshot: {
    label: "Full credit assessment",
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-1B",
      "CP-DR",
      "CP-NEWS",
      "CP-1C",
      "CP-1D",
      "CP-2",
      "CP-2A",
      "CP-2D",
      "CP-2E",
      "CP-2G",
      "CP-4",
      "CP-3C",
      "CP-3",
      "CP-5",
      "CP-6",
    ],
  },
  deep_credit_assessment: {
    label: "Deep credit assessment",
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-1B",
      "CP-DR",
      "CP-NEWS",
      "CP-1C",
      "CP-1D",
      "CP-2",
      "CP-4",
      "CP-2A",
      "CP-2E",
      "CP-2D",
      "CP-2G",
      "CP-2H",
      "CP-3D",
      "CP-3C",
      "CP-4C",
      "CP-3",
      "CP-5",
      "CP-6",
    ],
  },
  earnings_update: {
    label: "Earnings Update",
    // Owner, 2026-11-16: CP-1A joins (docs/rulings/2026-11-16-earnings-update-cp1a.md).
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-1B",
      "CP-1D",
      "CP-DR",
      "CP-NEWS",
      "CP-2E",
      "CP-5",
    ],
  },
  relative_value: {
    label: "Relative Value",
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1C",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2D",
      "CP-2E",
      "CP-3",
      "CP-3C",
      "CP-3D",
      "CP-5",
    ],
  },
  covenant_refinancing: {
    label: "Covenant & Refinancing",
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-1A",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2A",
      "CP-2D",
      "CP-2E",
      "CP-2G",
      "CP-4",
      "CP-3C",
      "CP-5",
    ],
  },
  distressed_restructuring: {
    label: "Distressed & Restructuring",
    modules: [
      "CP-0",
      "CP-1",
      "CP-1A",
      "CP-1C",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2A",
      "CP-2E",
      "CP-2G",
      "CP-2H",
      "CP-4",
      "CP-4C",
      "CP-5",
    ],
  },
  portfolio_decision: {
    label: "Portfolio Decision",
    modules: [
      "CP-0",
      "CP-1",
      "CP-MODEL",
      "CP-DR",
      "CP-NEWS",
      "CP-2",
      "CP-2E",
      "CP-3",
      "CP-5",
      "CP-6",
    ],
  },
  custom: {
    label: "Custom selection",
    // Owner, 2026-11-26: the modules a run names are the analyst's list; the preset is the least
    // the contract holds (CP-0 and CP-1). The launcher completes the list.
    modules: ["CP-0", "CP-1"],
  },
  credit_screening: {
    label: "Credit screening",
    // A screen, not an assessment (owner, 2026-11-25; PR 6): CP-L10 names where a full one is needed.
    modules: ["CP-0", "CP-1", "CP-DR", "CP-NEWS", "CP-L10"],
  },
};
/** `CP-MODEL` publishes the forecast and makes no model call: it is sent, never drawn as a module. */
export const FORECAST_CODE = "CP-MODEL";

/** The modules a pathway draws and counts: its list without the forecast. */
export function drawnModules(modules: readonly string[]) {
  return modules.filter((code) => code !== FORECAST_CODE);
}

export function pathwayModules(pathway: string) {
  return Object.hasOwn(PATHWAYS, pathway) ? (PATHWAYS[pathway]?.modules ?? []) : [];
}

const MODULE_NAMES: Readonly<Record<string, string>> = {
  "CP-0": "Source readiness",
  "CP-1": "Financial foundation",
  "CP-1A": "Business & governance",
  "CP-DR": "Research questions",
  "CP-NEWS": "Issuer news",
  "CP-4": "Legal & covenants",
  "CP-2": "Fundamental credit",
  "CP-2A": "Downside",
  "CP-2E": "Rates, FX & hedging",
  "CP-2G": "Forward credit model",
  "CP-3": "Security selection",
  "CP-5": "Evidence validation",
  "CP-6": "Committee decision",
  "CP-8": "Changes since the last run",
  "CP-1B": "Earnings changes",
  "CP-1C": "Peer benchmark",
  "CP-1D": "Earnings quality",
  "CP-2D": "Liquidity",
  "CP-2H": "Ratings & triggers",
  "CP-3C": "Refinancing & LME",
  "CP-3D": "Market-implied risk",
  "CP-4C": "Recovery & fulcrum",
  "CP-2C": "Sponsor and governance",
  "CP-1E": "Adjusted debt",
  "CP-2B": "Event and catalyst risk",
  "CP-2F": "Environmental, social and governance risks",
  "CP-3A": "Instrument priority and recovery",
  "CP-3B": "Portfolio fit",
  "CP-4A": "Covenant capacity",
  "CP-4B": "Structural priority",
  "CP-4D": "Intercreditor control",
  "CP-5A": "Cross-module audit",
  "CP-6A": "Portfolio posture",
  "CP-L10": "Short credit snapshot",
  "CP-MODEL": "Cash flow model",
};

/** A module's name in one pathway where it differs from the default (ruling C6). */
const PATHWAY_MODULE_NAMES: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  credit_screening: { "CP-L10": "Credit screening" },
};

/** What a reader sees for a methodology module the page has no name for: never its code. */
export const UNNAMED_MODULE = "Unnamed module";

/**
 * The methodology's module ids and aliases that have no reader name here
 * (src/deploy_vii/methodology.json); with `MODULE_NAMES` they are every module code there is.
 */
const UNNAMED_CODES: ReadonlySet<string> = new Set([
  ...["CP-MEMO", "CP-OS", "CP-PARSE", "CP-L20", "CP-L23", "CP-L30", "CP-L40"],
]);

/**
 * A methodology module code's reader name, the unnamed wording for one that has none, or null for
 * anything that is not a methodology code (an issuer's "CP-10", commercial paper's "CP-BACKSTOP").
 * `pathway` is the run's pathway: a module the pathway names differently reads by that name.
 */
export function moduleCodeName(code: string, pathway?: string | null): string | null {
  const named =
    pathway && Object.hasOwn(PATHWAY_MODULE_NAMES, pathway)
      ? PATHWAY_MODULE_NAMES[pathway]?.[code]
      : undefined;
  if (named) return named;
  if (Object.hasOwn(MODULE_NAMES, code)) return MODULE_NAMES[code] ?? null;
  return UNNAMED_CODES.has(code) ? UNNAMED_MODULE : null;
}

/**
 * The reader's name for a module id held in a module field (never for free text: `serviceText`).
 * A code is never returned: an id shaped as one that the page cannot name reads as unnamed. So does
 * an empty id. An id that is no code ("Report") stays as written. `pathway` is the run's pathway,
 * where a run's modules are named.
 */
export function moduleName(id: string, pathway?: string | null) {
  return moduleCodeName(id, pathway) ?? (/^(?:CP-[A-Z0-9]+|\s*)$/.test(id) ? UNNAMED_MODULE : id);
}

/** Reader-safe URL slug for a module display name (e.g. "Issuer news" -> "issuer-news"). */
export function moduleSlug(name: string) {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

/**
 * Replaces each whole, exact methodology module code in written text with the module's name. Any
 * other "CP-…" word (commercial paper's "CP-backed", a case named "CP-10") is the writer's own and
 * stays as written.
 */
export function serviceText(text: string, pathway?: string | null) {
  return text.replace(
    /(?<![\w-])CP-[A-Z0-9]+(?![\w-])/g,
    (code) => moduleCodeName(code, pathway) ?? code,
  );
}

/** The changes line without the launcher's "changes:" label or the service's `(not used: <run>: <why>)` note, which names a run id. */
export function changesSentence(changes: string) {
  const text = serviceText(changes.replace(/^\s*changes:\s+/i, ""));
  const kept = text.replace(/\s*\(not used:[\s\S]*$/, "");
  return kept === text
    ? text
    : `${kept.replace(/\.$/, "")}. An earlier run exists but could not be used for comparison.`;
}

export function pathwayName(pathway: string) {
  if (Object.hasOwn(PATHWAYS, pathway)) return PATHWAYS[pathway]?.label ?? pathway;
  return pathway === "short_snapshot" ? "Short credit snapshot" : pathway.replaceAll("_", " ");
}

export function isPendingReport(error: unknown) {
  return error instanceof RequestError && error.status === 404;
}
