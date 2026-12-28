import {
  publishedRunForFolder,
  runPathway,
  type CatalogueRun,
  type LibraryIndex,
  type LibraryRun,
} from "../publishedReport";
import { sectorStated } from "../sectorStated";
import { groupIssuers, type IssuerGroup } from "../libraryRows/group";
import { nextDatedEvent } from "../libraryRows/nextEvent";
import { calendarSnapshot, type CalendarPayload } from "./calendarPayload";
import type { FigureCell, LibraryRunEntry, LibraryTableRow } from "./model";

export type LibraryDesk = "configured" | "not configured" | "unreadable" | "last good" | "absent";

/** Financial foundation's secured leverage as the reply writes it: a figure, or a gap with its reason. */
type SecuredLeverage = {
  key: string;
  period: string | null;
  unit: string | null;
  gap?: string;
  value?: string;
  /** The handoff row the reading is from (T5c): absent when the reply carries none. */
  line?: number;
  source?: { output: string; sha256: string };
};

type RvIssuer = {
  sectorL1: string;
  sectorL2?: string;
  indexRating?: string;
  sectorReason?: string;
  ratingReason?: string;
};

export type CompletenessChip = {
  available: boolean;
  state: string;
  pathway?: string;
  withheld?: boolean;
  reason?: string;
  count7d?: number;
};
export type CompletenessRecord = Partial<Record<"R" | "F" | "C" | "M" | "S", CompletenessChip>>;
type LibraryPortfolio = {
  key: string;
  name: string;
  portfolioScope: "standing" | "run";
  asOf?: string | null;
  issuerKeys: string[];
  runFolder?: string;
  error?: string;
};
type LibraryWatchlist = {
  id: string;
  name: string;
  kind: "issuers" | "instruments";
  items: string[];
  issuerKeys?: string[];
  ownerId?: number;
  shared?: boolean;
  deskDefault?: boolean;
  preset?: boolean;
  revision?: number;
  createdAt?: string;
  updatedAt?: string;
};

/** The Library reply: `LibraryIndex` plus the RV book and, per run, its Calendar payload, secured leverage, completeness, and scopes. */
export type LibraryReply = Omit<LibraryIndex, "workspace"> & {
  workspace: { runs: Record<string, LibraryRun & ReplyRunExtra> };
  rv?: { desk: string; issuers: Record<string, RvIssuer> };
  completeness?: Record<string, CompletenessRecord>;
  portfolios?: LibraryPortfolio[];
  watchlists?: LibraryWatchlist[];
  signalState?: "ok" | "empty" | "unavailable";
  saveAuthority?: boolean;
};
type ReplyRunExtra = { calendar?: CalendarPayload; securedLeverage?: SecuredLeverage };

const DESKS: readonly LibraryDesk[] = [
  "configured",
  "not configured",
  "unreadable",
  "last good",
  "absent",
];

/** The RV book's state; a missing book, or a state the reader does not know, is "absent". */
export function libraryDesk(index: LibraryReply): LibraryDesk {
  const desk = index.rv?.desk;
  return DESKS.find((known) => known === desk) ?? "absent";
}

type Metric = CatalogueRun["metrics"][string];

function figure(key: string, metric: Metric | undefined): FigureCell | null {
  const value = metric?.value;
  if (value === null || value === undefined || value === "") return null;
  if (typeof metric?.unit !== "string" || typeof metric.period !== "string") return null;
  return {
    key,
    value: String(value),
    unit: metric.unit,
    period: metric.period,
    ...(metric.prior ? { prior: metric.prior } : {}),
    ...(metric.change === undefined ? {} : { change: metric.change }),
    ...(metric.basis === undefined ? {} : { basis: metric.basis }),
    ...(metric.label === undefined ? {} : { label: metric.label }),
  };
}

type Gap = NonNullable<LibraryTableRow["gaps"]>[number];

type Secured = { cell: FigureCell | null; gap?: Gap };

function securedFigure(secured: SecuredLeverage | undefined): Secured {
  if (!secured) return { cell: null };
  const where = {
    ...(secured.line === undefined ? {} : { line: secured.line }),
    ...(secured.source === undefined ? {} : { source: secured.source }),
  };
  if (secured.gap !== undefined)
    return { cell: null, gap: { field: "securedLev", reason: secured.gap, ...where } };
  const cell = figure(secured.key, secured);
  return { cell: cell && { ...cell, ...where } };
}

function nextEventOf(
  record: [string, ReplyRunExtra & LibraryRun] | undefined,
): Pick<LibraryTableRow, "nextEvent" | "nextEventState"> {
  const run = record?.[1];
  if (!record || !run?.calendar) return { nextEvent: null, nextEventState: "unknown" };
  const found = nextDatedEvent(calendarSnapshot(record[0], run.calendar), run.folder);
  if (typeof found === "string") return { nextEvent: null, nextEventState: found };
  return {
    nextEvent: {
      date: found.date,
      label: found.name,
      from: found.from,
      status: found.status,
      withinRecordedPeriod: found.withinRecordedPeriod,
      unplaced: found.unplaced,
      href: found.href,
    },
  };
}

type Sectors = Pick<LibraryTableRow, "sectorL1" | "sectorL2" | "rating" | "stale">;

const NOT_KNOWN: Sectors = { sectorL1: "Sector not known", sectorL2: null, rating: null };

/** The RV book's stated reasons for a missing sector or rating, as gaps. The reply's sector reason explains the missing Sector L2 and is never attached to a cell that holds a value. */
function reasonGaps(held: RvIssuer | undefined): Gap[] {
  const gaps: Gap[] = [];
  if (held?.sectorReason && !held.sectorL2)
    gaps.push({ field: "sectorL2", reason: held.sectorReason });
  if (held?.ratingReason) gaps.push({ field: "rating", reason: held.ratingReason });
  return gaps;
}

/** The reply's `sectorReason` for an issuer the RV book does not hold: `rv_matching.NO_ROW` in `src/deploy_workflow/rv_matching.py`. */
const NO_RV_ROW = "no RV book row";

/** C-O22: the drawn run's own catalogue sector, only for an issuer the RV book does not hold; nothing when the run states none. */
function runSectorOf(
  held: RvIssuer | undefined,
  sector: string | undefined,
): { runSector?: string } {
  return held?.sectorReason === NO_RV_ROW && sectorStated(sector) ? { runSector: sector } : {};
}

/** Why a row reads "Sector not known" under a readable desk: its run has no record to take the issuer key from. */
const NO_RUN_RECORD: Gap = {
  field: "sectorL1",
  reason: "This issuer has no published run record to look up in the RV book.",
  besideValue: true,
};

function sectorsOf(
  index: LibraryReply,
  issuerKey: string | undefined,
): { sectors: Sectors; gaps: Gap[]; held?: RvIssuer } {
  const desk = libraryDesk(index);
  if (desk !== "configured" && desk !== "last good") return { sectors: NOT_KNOWN, gaps: [] };
  if (issuerKey === undefined) return { sectors: NOT_KNOWN, gaps: [NO_RUN_RECORD] };
  const held = index.rv?.issuers[issuerKey];
  const sectors: Sectors = held
    ? { sectorL1: held.sectorL1, sectorL2: held.sectorL2 ?? null, rating: held.indexRating ?? null }
    : { sectorL1: "Unclassified", sectorL2: "Unclassified", rating: null };
  return {
    sectors: desk === "last good" ? { ...sectors, stale: true } : sectors,
    gaps: reasonGaps(held),
    held,
  };
}

function runEntries(group: IssuerGroup): LibraryRunEntry[] {
  return group.entries.map((entry) => ({
    id: entry.id,
    date: entry.date,
    pathway: runPathway(group.runsById.get(entry.id) ?? { pathway: null }, entry),
    period: entry.period,
  }));
}

function rowOf(index: LibraryReply, group: IssuerGroup): LibraryTableRow {
  const drawn = group.newest;
  const records = Object.entries(index.workspace.runs).filter(([, run]) => run.folder === drawn.id);
  const found = records[0];
  // Coverage reads the LAST record of the folder: its issuer key, else the folder.
  const last = records.at(-1)?.[1];
  const coverageKey = last ? last.issuerKey || last.folder : undefined;
  const secured = securedFigure(found?.[1].securedLeverage);
  const desk = sectorsOf(index, coverageKey);
  const gaps = [...(secured.gap ? [secured.gap] : []), ...desk.gaps];
  const latest = group.latest;
  const latestRecord = !latest
    ? undefined
    : latest.catalogue.id === drawn.id
      ? found
      : publishedRunForFolder(index.workspace.runs, latest.catalogue.id);
  const latestRun =
    latest && latestRecord && latest.catalogue.id !== drawn.id
      ? {
          pathway: runPathway(latestRecord[1], latest.catalogue),
          period: latest.catalogue.period,
          asOf: latest.catalogue.date,
          state: latest.state,
        }
      : undefined;
  return {
    id: group.key,
    issuer: drawn.name,
    ...desk.sectors,
    ...runSectorOf(desk.held, drawn.sector),
    pathway: group.pathway,
    period: drawn.period,
    ...(coverageKey ? { coverageKey } : {}),
    state: group.state,
    asOf: drawn.date,
    ...(latestRun ? { latestRun } : {}),
    totalLev: figure("leverage", drawn.metrics.leverage),
    securedLev: secured.cell,
    netLev: figure("net_leverage", drawn.metrics.net_leverage),
    intCover: figure("coverage", drawn.metrics.coverage),
    ...nextEventOf(latestRecord),
    runs: runEntries(group),
    ...(gaps.length ? { gaps } : {}),
  };
}

export type EvidenceDocument = {
  date: string | null;
  documentName: string;
  issuerKey: string;
  issuerName: string;
  documentType: string;
  runAsOf: string | null;
  runFolder: string;
  source: string;
  evidenceUrl: string;
};
export type EvidenceReply = {
  documents: EvidenceDocument[];
  totalCount: number;
  facets?: {
    documentTypes?: string[];
    sources?: string[];
    issuers?: { issuerKey: string; issuerName: string }[];
  };
};
type EvidenceFacet = "issuer" | "documentType" | "source";
export type EvidenceFilters = { query: string } & Record<EvidenceFacet, string | null>;

export function evidenceQuery(f: EvidenceFilters): string {
  const p = new URLSearchParams();
  if (f.query.trim()) p.set("q", f.query.trim());
  if (f.issuer) p.set("issuerKey", f.issuer);
  if (f.documentType) p.set("documentType", f.documentType);
  if (f.source) p.set("source", f.source);
  return p.size ? `?${p.toString()}` : "";
}

export function matchesEvidenceDoc(d: EvidenceDocument, f: EvidenceFilters): boolean {
  if (f.issuer && d.issuerKey !== f.issuer) return false;
  if (f.documentType && d.documentType.toLowerCase() !== f.documentType.toLowerCase()) return false;
  if (f.source && d.source.toLowerCase() !== f.source.toLowerCase()) return false;
  const q = f.query.trim().toLowerCase();
  return (
    !q ||
    `${d.documentName}\0${d.issuerName}\0${d.issuerKey}\0${d.documentType}\0${d.source}\0${d.runFolder}`
      .toLowerCase()
      .includes(q)
  );
}

/** One row per issuer, with credit metrics from the selected entry and Calendar from the latest report. */
export function libraryTableRows(index: LibraryReply, pathway = "all"): LibraryTableRow[] {
  return groupIssuers(index, pathway).map((group) => rowOf(index, group));
}
