import { requestAhead } from "./ahead";
import { asSentence } from "./useResource";
import { comparePeriodKeys, periodKey } from "@/utils/periodOrder";

/**
 * Coverage's reply (`react_frontend/coverage.py`). Every `text` is the module's own; `at` only
 * sorts and screens. Nothing here averages, differences or scores a delivered value.
 */
type CellState =
  "assessed" | "not-assessable" | "unreadable" | "no-handoff" | "not-in-pathway" | "plan-unknown";
/** `gaps` counts what the handoff states as missing; `issue` is a fixed table not in its shape. */
type Cell = {
  state: CellState;
  gaps?: number;
  issue?: boolean;
  /** Typed-table rows whose field name no list holds; counted, never dropped silently. */
  unknownFields?: number;
};
/** A typed module's state in the issuer's newest run (R15-10): `typed`, `not in this run`
 * (the module ran, no typed table), `not in pathway`, `unreadable`, or the cell's own state. */
type TypedState = {
  state: string;
  reason?: string;
  unknownFields?: number;
};
/** The Library's run state word for a published run, computed by the server (R17-18). */
type RunState = "Delivered" | "Partial" | "Unverified" | "Test preview";
export type CoverageRun = {
  key: string;
  folder: string;
  asOf: string | null;
  pathway: string | null;
  pathwayTitle: string | null;
  /** The Library's state word for the run, always written by the server (R17-18); optional in the
   * type so replies read before it was added still parse. Screens save and filter on it. */
  state?: RunState;
  /** How many other runs of the issuer share this run's as-of date. */
  sharedWith?: number;
  cells: Record<string, Cell>;
  other: readonly ({ code: string; title: string } & Cell)[];
};
export type Issuer = {
  key: string;
  name: string;
  sector: string | null;
  /** The run folder's other written names of the issuer, for exact peer matching. */
  aliases?: readonly string[];
  /** Each typed module's state, by module code. */
  typed?: Record<string, TypedState>;
  /** Newest first. */
  runs: readonly CoverageRun[];
};
export type Field = {
  id: string;
  module: string;
  group: string;
  label: string;
  kind: "number" | "text" | "choice";
  /** A number field read down periods can be ranked; one read down the issuer's own rows cannot. */
  series?: "period" | "row";
};
export type Fact = {
  field: string;
  issuer: string;
  run: string;
  period: string | null;
  row: string | null;
  text: string;
  at: number | null;
  gap?: boolean;
  /** The column heading as the module wrote it, where it is the adjusted twin of the field's. */
  heading?: string;
  /** A row table's Direction cell as the module wrote it ("Passes below"); period tables carry none. */
  direction?: string;
  unit?: string;
  basis?: string;
  /** The table's typed Quote date cell, kept distinct from the run's as-of date. */
  quoteDate?: string;
  impact?: string;
  confidence?: string;
  /** Typed fact: its Field cell as written, the written qualifier, and why a gap is one. */
  typed?: boolean;
  qualifier?: string;
  written?: string;
  reason?: string;
  /** The period group the fact joins (`periodGroups`), where its Period is one of the issuer's. */
  group?: string;
  /** An older chart fact re-stated under its typed field: the chart field it came from. */
  mappedFrom?: string;
  line: number;
  output: string;
  sha256: string;
};
type PeriodGroup = {
  id: string;
  kind: string;
  year: number;
  quarter: number;
  label: string;
  issuerCount: number;
  members: readonly { issuer: string; name: string; period: string; end: string }[];
  /** Set where the members' period ends fall in different months. */
  note?: string;
};
type PeriodGroups = {
  groups: readonly PeriodGroup[];
  leftOut: readonly { issuer: string; name: string; period: string | null; reason: string }[];
  /** The group that opens: the most issuers; a tie goes to the newest. */
  opens: string | null;
};
/** A market value as the file wrote it; `unit` is the measure's written unit (R15-17). */
type MarketValue = { text?: string; missing?: boolean; unit?: string };
/** One RV-book cell as sent: a value, or missing with the token the book held (if any). */
type RvToken =
  { text: string; kind: "text" | "number" | "date" } | { missing: true; token?: string };
/** One issuer's sector as the RV book gives it; "Unclassified" is `l1` with `source` "none". */
type SectorEntry = {
  l1: string;
  l2: string | null;
  l3: string | null;
  subGroup: string | null;
  source: "bics" | "tab mapping" | "none";
  reason: string | null;
  /** The one tab the issuer's rows are on; null for no rows, two tabs, or differing sectors. */
  tab: string | null;
};
/** One tab holding rows; `headers` maps the canonical heading to the heading as written. */
type MarketTab = {
  tab: string;
  readAt: string | null;
  stale: boolean;
  headers: Record<string, string>;
  sector: { l1: string; l2: string } | null;
};
type RvBlockWire = {
  tab: string;
  line: number;
  columns: readonly string[];
  headers: Record<string, string>;
  missing: readonly string[];
  rows: readonly Record<string, RvToken>[];
};
type MarketInstrument = {
  issuer: string;
  line: number;
  instrument: string;
  seniority: string;
  /** `1L`, `2L`, `secured`, `unsecured`, else the written text (R15-26). */
  seniorityGroup?: string;
  /** Null where the RV book states none (3.10); never an empty string from the desk. */
  currency: string | null;
  maturity: { text: string | null; reason?: string };
  tenor: string | null;
  ratings: readonly { agency: string; rating: string; date: string | null; watch?: string }[];
  composite: string;
  compositeBucket: string;
  computed: boolean;
  unmapped?: readonly { agency: string; rating: string; reason: string }[];
  price: MarketValue;
  size: MarketValue;
  yield: MarketValue;
  dm: MarketValue;
  spread: MarketValue;
  /** The RV book tab the row is on. */
  tab: string;
  /** Every cell of the row, by canonical heading. */
  rv: Record<string, RvToken>;
  /** The stored OpenFIGI result; null when the FIGI was not checked. */
  figi: { flags: readonly string[]; failure: string | null } | null;
};
type IssuerRating = {
  composite: string;
  bucket: string;
  /** "context not read" when the run's context was refused, so none could be entered. */
  reason?: string;
  /** "market", "entered at run start", or null when none. */
  source: string | null;
  instrument: string | null;
  agencies: readonly { agency: string; rating: string; date: string | null; watch?: string }[];
  unmapped: readonly { agency: string; rating: string; reason: string }[];
};
type Market = {
  readAt: string | null;
  stale: boolean;
  /** Why the latest read failed, path-free; null before a read, after a good one, or when stale by age. */
  lastError: string | null;
  bands: Record<string, readonly number[]>;
  instruments: readonly MarketInstrument[];
  issuers: Record<string, IssuerRating>;
  /** One entry per issuer key. */
  sectors: Record<string, SectorEntry>;
  /** The issuer keys the book gave at least one row. */
  matched: readonly string[];
  tabs: readonly MarketTab[];
  sectorAverages: readonly (RvBlockWire & { sector: { l1: string; l2: string } | null })[];
  indexStatistics: readonly RvBlockWire[];
};
type PeerEntry = {
  issuer: string;
  name: string;
  named: boolean;
  netLeverage: string | null;
};
/** Period group id, then issuer key, to that issuer's three nearest peers. */
type Peers = Record<
  string,
  Record<
    string,
    { computed: boolean; fewer: boolean; netLeverage: string | null; peers: readonly PeerEntry[] }
  >
>;
/** Signal's News for one Library issuer (R17-5). An issuer with no linked Signal issuer is not a
 * key of `Coverage.news`; a linked one with no stories reads `count7d: 0`. */
type IssuerNews = {
  count7d: number;
  flag: "rating action" | "filing" | null;
  latest: { headline: string; date: string } | null;
  stories: readonly { headline: string; date: string; kind: string; id: number }[];
  /** The hash-router path of the issuer's Signal page. */
  channel: string;
};
export type Coverage = {
  columns: readonly { code: string; title: string }[];
  issuers: readonly Issuer[];
  fields: readonly Field[];
  facts: readonly Fact[];
  periodGroups?: PeriodGroups;
  /** Null without a market desk (the retained preview). */
  market?: Market | null;
  /** "market data unavailable" when the market file could not be read. */
  marketError?: string | null;
  peers?: Peers;
  /** News by issuer key; absent where Signal is not live. */
  news?: Record<string, IssuerNews>;
  /** "news unavailable" when Signal's store could not be read; `news` is then absent. */
  newsError?: string;
  /** Set when the publication is a retained test preview; the page says so, as the Library does. */
  preview?: { reason: string } | null;
};

export const COVERAGE_ADDRESS = "/connected/coverage";

export async function getCoverage(signal: AbortSignal): Promise<Coverage | null> {
  const response = await requestAhead(COVERAGE_ADDRESS, signal);
  if (!response.ok) {
    // The service's own sentence when the reply carries one; the title already says what failed.
    const body: unknown = await response.json().catch(() => null);
    const said = (body as { error?: unknown } | null)?.error;
    throw new Error(
      typeof said === "string" && said.trim()
        ? asSentence(said)
        : `The service could not complete this request (${String(response.status)}).`,
    );
  }
  return (await response.json()) as Coverage | null;
}

/** The run every view reads for an issuer: its newest. The reply carries facts for that run only. */
export function latestRun(issuer: Issuer): CoverageRun | undefined {
  return issuer.runs[0];
}

export function factsOf(data: Coverage, run: string, field?: string): Fact[] {
  return data.facts.filter((fact) => fact.run === run && (!field || fact.field === field));
}

/**
 * Period labels in the one period order (`periodKey`): fiscal years oldest first, then year to
 * date, last twelve months, pro forma and forecast periods. `ordered` is true only when the rule
 * reads every distinct label (or there is one label); then the labels are sorted. Otherwise the
 * order is the modules' own, as first written, and `ordered` is false: nothing may be drawn that
 * depends on the order. Labels are compared as written; two periods match only when equal.
 */
function inOrder(periods: readonly string[]): { periods: string[]; ordered: boolean } {
  const distinct = [...new Set(periods)];
  const keyed = distinct.flatMap((period) => {
    const key = periodKey(period);
    return key ? [{ period, key }] : [];
  });
  if (keyed.length !== distinct.length) return { periods: distinct, ordered: distinct.length <= 1 };
  keyed.sort((a, b) => comparePeriodKeys(a.key, b.key));
  return { periods: keyed.map(({ period }) => period), ordered: true };
}

function newestFacts(data: Coverage, issuers: readonly Issuer[], field: string): Fact[] {
  return issuers.flatMap((issuer) => {
    const run = latestRun(issuer);
    return run ? factsOf(data, run.key, field) : [];
  });
}

/** The periods the issuers' newest runs state for a field, in reading order. */
export function periodsOf(data: Coverage, issuers: readonly Issuer[], field: string): string[] {
  return inOrder(newestFacts(data, issuers, field).flatMap((fact) => fact.period ?? [])).periods;
}

/** Whether the periods the newest runs state could be put in time order (see `inOrder`). */
export function periodsOrdered(data: Coverage, issuers: readonly Issuer[], field: string): boolean {
  return inOrder(newestFacts(data, issuers, field).flatMap((fact) => fact.period ?? [])).ordered;
}

type TrendSeries = {
  /** The issuer's name; two issuers of one name are numbered. */
  name: string;
  run: CoverageRun;
  /** One per period in `periods`; null where the run states no figure for it. */
  points: (Fact | null)[];
};

/** The reporting units the issuers' newest runs state a field's figures in: the most common first, ties by text. */
export function fieldUnits(data: Coverage, issuers: readonly Issuer[], field: string): string[] {
  const counts = new Map<string, number>();
  for (const fact of newestFacts(data, issuers, field)) {
    if (fact.at !== null) counts.set(fact.unit ?? "", (counts.get(fact.unit ?? "") ?? 0) + 1);
  }
  return [...counts.keys()].sort(
    (a, b) => (counts.get(b) ?? 0) - (counts.get(a) ?? 0) || (a < b ? -1 : a > b ? 1 : 0),
  );
}

/**
 * A field down the module's own periods, one line per issuer from its newest run, in one
 * reporting unit. How a figure moved between two runs is the Changes page's, not this one's.
 */
export function trend(
  data: Coverage,
  issuers: readonly Issuer[],
  field: string,
  unit: string,
): { periods: string[]; ordered: boolean; series: TrendSeries[] } {
  const found = issuers.flatMap((issuer) => {
    const run = latestRun(issuer);
    if (!run) return [];
    const facts = factsOf(data, run.key, field).filter(
      (fact) => fact.at !== null && fact.period !== null && (fact.unit ?? "") === unit,
    );
    return facts.length > 0 ? [{ issuer, run, facts }] : [];
  });
  const { periods, ordered } = inOrder(
    found.flatMap(({ facts }) => facts.flatMap((fact) => fact.period ?? [])),
  );
  const seen = new Map<string, number>();
  return {
    periods,
    ordered,
    series: found.map(({ issuer, run, facts }) => {
      const count = (seen.get(issuer.name) ?? 0) + 1;
      seen.set(issuer.name, count);
      return {
        name: count === 1 ? issuer.name : `${issuer.name} (${String(count)})`,
        run,
        // A period the run states twice has no one figure, so it draws no point.
        points: periods.map((period) => {
          const rows = facts.filter((fact) => fact.period === period);
          return rows.length === 1 ? (rows[0] ?? null) : null;
        }),
      };
    }),
  };
}
