import {
  runPathway,
  type CatalogueRun,
  type LibraryIndex,
  type LibraryRun,
} from "../publishedReport";
import {
  isIssuerAssessment,
  issuerGroups,
  relatedIssuerReports,
  reportDate,
  scopeLabel,
  selectIssuerEntry,
} from "../issuerEntry";
import { asOfDate, shortAsOfDate } from "../runFigures";

export type RunState = "Delivered" | "Partial" | "Test preview" | "No report published";

/** Another published report of the issuer the row links to: newer, or of the same as-of date. */
type RelatedReport = { catalogue: CatalogueRun; run: LibraryRun; timing: string };

/** One issuer of the library: its runs newest first, and what its selected run says about itself. */
export type IssuerGroup = {
  key: string;
  /** Newest first. */
  entries: CatalogueRun[];
  /**
   * The run the row draws: the newest verified Full or Deep assessment, else the newest verified
   * Lite, else the newest published run; under a pathway filter, the newest run of that pathway.
   */
  newest: CatalogueRun;
  /** The selected run when it has a published report to open, else the newest that has one. */
  linked: CatalogueRun | undefined;
  /** The ids of the runs that have a published report to open. */
  openable: ReadonlySet<string>;
  /** The selected run's published record, when it has one. */
  published: LibraryRun | undefined;
  pathway: string;
  state: RunState;
  /** Whether the selected run is a partial or non-assessment verified report, regardless of filter. */
  partial: boolean;
  /** The selected run's scope in words, when it is published. */
  scope: string | undefined;
  /** Unfiltered, the issuer has no verified assessment, so the row says so. */
  assessmentUnavailable: boolean;
  related: RelatedReport[];
  /** The runs a search reads: every candidate run, as the selection had them. */
  searched: CatalogueRun[];
  /** Published metadata by catalogue folder id, for same-day disambiguation and search. */
  runsById: ReadonlyMap<string, LibraryRun>;
  /** Every run's own state, so a newer unpublished run reads "No report published" beside a delivered one. */
  runStates: ReadonlyMap<string, RunState>;
};

/** One run's state: no published record, a test preview, a partial or non-assessment report, or delivered. */
function runStateOf(run: LibraryRun | undefined, preview: boolean): RunState {
  if (!run) return "No report published";
  if (preview) return "Test preview";
  const partial =
    run.assessmentScope === "partial" ||
    (run.publicationVerified === true && !isIssuerAssessment(run));
  return partial ? "Partial" : "Delivered";
}

export const RUN_STATES: readonly RunState[] = [
  "Delivered",
  "Partial",
  "Test preview",
  "No report published",
];

/** The sectors and pathways of every run in the library, for the filters; a pathway filter does not narrow them. */
export function libraryChoices(index: LibraryIndex): { sectors: string[]; pathways: string[] } {
  const items = [...issuerGroups(index).values()].flat();
  const distinct = (values: string[]) => [...new Set(values)].filter(Boolean).sort();
  return {
    sectors: distinct(items.map(({ catalogue }) => catalogue.sector)),
    pathways: distinct(
      items.map(({ run, catalogue }) => runPathway(run ?? { pathway: null }, catalogue)),
    ),
  };
}

/** The category slots (1 to 8) a sector dot may take: 1, 2 and 7 are left to better, worse and chrome. */
const SECTOR_SLOTS = [3, 4, 5, 6, 8] as const;
export type SectorSlot = (typeof SECTOR_SLOTS)[number];

/**
 * Each sector's category slot: the distinct, non-empty sectors in the order the service first
 * listed them, unfiltered, so a filter never changes a colour; the first five take slots 3, 4, 5,
 * 6, 8 and every further sector takes slot 8.
 */
export function sectorSlots(index: LibraryIndex): Map<string, SectorSlot> {
  const admitted = new Set(
    [...issuerGroups(index).values()].flat().map(({ catalogue }) => catalogue.id),
  );
  const sectors = index.catalogue.real
    .filter(({ id, sector }) => admitted.has(id) && sector)
    .map(({ sector }) => sector);
  return new Map(
    [...new Set(sectors)].map((sector, at) => [sector, SECTOR_SLOTS[at] ?? 8] as const),
  );
}

/** Normalized UTC sort key preserving sub-millisecond fractional digits. */
function publishedOrderKey(at: string | null | undefined): { ms: number; iso: string } {
  const raw = at?.trim() ?? "";
  if (!raw) return { ms: Number.NEGATIVE_INFINITY, iso: "" };
  const parsed = Date.parse(raw);
  if (!Number.isFinite(parsed)) return { ms: Number.NEGATIVE_INFINITY, iso: raw };
  const fraction = /\.(\d{1,6})/.exec(raw)?.[1]?.padEnd(6, "0") ?? "000000";
  return { ms: parsed, iso: `${new Date(parsed).toISOString().slice(0, 19)}.${fraction}` };
}

export function comparePublishedAt(
  a: string | null | undefined,
  b: string | null | undefined,
): number {
  const left = publishedOrderKey(a);
  const right = publishedOrderKey(b);
  if (left.ms !== right.ms) return left.ms - right.ms;
  return left.iso.localeCompare(right.iso);
}

/**
 * One group per issuer, in the order the service first listed the issuer. With `pathway` other
 * than "all", only that pathway's runs are candidates and an issuer with none is left out.
 */
export function groupIssuers(index: LibraryIndex, pathway = "all"): IssuerGroup[] {
  const filtered = pathway !== "all";
  return [...issuerGroups(index)].flatMap(([key, group]) => {
    // A run the service has not verified as published stays in its issuer's row, with its own
    // state, but has no report to open or to stand for the issuer.
    const items = group.map(({ catalogue, run }) => ({
      catalogue,
      run: run?.publicationVerified === false ? undefined : run,
    }));
    const candidates = filtered
      ? items.filter(
          ({ run, catalogue }) => runPathway(run ?? { pathway: null }, catalogue) === pathway,
        )
      : items;
    const selected = selectIssuerEntry(candidates, filtered);
    if (!selected) return [];
    const runsById = new Map<string, LibraryRun>();
    for (const { catalogue, run } of items) {
      if (run) runsById.set(catalogue.id, run);
    }
    const entries = items
      .map(({ catalogue }) => catalogue)
      .sort(
        (a, b) =>
          reportDate(b.date).localeCompare(reportDate(a.date)) ||
          b.date.localeCompare(a.date) ||
          comparePublishedAt(runsById.get(b.id)?.publishedAt, runsById.get(a.id)?.publishedAt),
      );
    const openable = new Set(items.flatMap(({ run, catalogue }) => (run ? [catalogue.id] : [])));
    const published = selected.run;
    const assessmentUnavailable = !filtered && !isIssuerAssessment(published);
    const isPartial =
      Boolean(published) &&
      (published?.assessmentScope === "partial" ||
        (published?.publicationVerified === true && !isIssuerAssessment(published)));
    const state = runStateOf(published, Boolean(index.preview));
    return [
      {
        key,
        entries,
        newest: selected.catalogue,
        linked: published ? selected.catalogue : entries.find((entry) => openable.has(entry.id)),
        openable,
        published,
        pathway: runPathway(published ?? { pathway: null }, selected.catalogue),
        state,
        partial: isPartial,
        scope: published ? scopeLabel(published) : undefined,
        assessmentUnavailable,
        related: relatedIssuerReports(items, selected).flatMap(({ catalogue, run, timing }) =>
          run ? [{ catalogue, run, timing }] : [],
        ),
        searched: candidates.map(({ catalogue }) => catalogue),
        runsById,
        runStates: new Map(
          items.map(({ catalogue, run }) => [
            catalogue.id,
            runStateOf(run, Boolean(index.preview)),
          ]),
        ),
      },
    ];
  });
}

/** Whether any candidate run's name, sector, period, pathway, or ISO/displayed date holds every typed word. */
export function matchesQuery(group: IssuerGroup, query: string): boolean {
  const wanted = query.trim().toLowerCase();
  if (!wanted) return true;
  const parts = wanted.split(/\s+/);
  return group.searched.some((run) => {
    const pathway = runPathway(group.runsById.get(run.id) ?? { pathway: null }, run);
    const haystack = [
      run.name,
      run.issuer,
      run.ticker ?? "",
      run.title,
      pathway,
      run.sector,
      run.period,
      run.date,
      asOfDate(run.date),
      shortAsOfDate(run.date),
    ]
      .join(" ")
      .toLowerCase();
    return parts.every((part) => haystack.includes(part));
  });
}
