import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { asOfDate } from "../runFigures";

/** One figure of a row, as the reply writes it. `value` is decimal text; never a number. */
export type FigureCell = {
  /** The catalogue metric key, for `tone` (e.g. "leverage", "net_leverage", "coverage"). */
  key: string;
  value: string;
  unit: string;
  period: string;
  /** The same figure one year earlier; absent when the run holds none. */
  prior?: { value: string; period: string };
  /** `current - prior` as the reply wrote it; absent when there is no prior. */
  change?: string;
  /** The basis the catalogue states for the figure, as written. */
  basis?: string;
  /** The heading the catalogue states the figure under, when not the plain name. */
  label?: string;
  /** Where the reply says the figure is read from, when it says (Secured lev only). */
  line?: number;
  source?: { output: string; sha256: string };
};

export type LibraryRunEntry = {
  id: string;
  /** ISO 8601 date or date-time; the expanded row lists runs newest first by it. */
  date: string;
  pathway: string;
  period: string;
};

type ReportSummary = { pathway: string; period: string; asOf: string; state: string };

export type LibraryTableRow = ReportSummary & {
  id: string;
  issuer: string;
  /** BICS Sector; "Unclassified" when the RV book does not hold the issuer (O-22 default). */
  sectorL1: string;
  /** BICS Industry Group; "Unclassified" when the RV book does not hold the issuer (O-22), null when the book gives none (drawn `–`). */
  sectorL2: string | null;
  /** The drawn run's catalogue sector, carried only when the RV book does not hold the issuer (C-O22); drawn as "Run sector". */
  runSector?: string;
  /** The key `/coverage?issuer=` accepts, from the reply's last run record of the drawn run's folder; absent draws no link. */
  coverageKey?: string;
  /** The latest report, when different from the selected credit metrics run. */
  latestRun?: ReportSummary;
  totalLev: FigureCell | null;
  /** Financial foundation's "secured leverage"; drawn under the header "Secured lev" (O-18 revised). */
  securedLev: FigureCell | null;
  netLev: FigureCell | null;
  intCover: FigureCell | null;
  rating: string | null;
  nextEvent: {
    date: string;
    label: string;
    status?: string;
    /** Start of the event as the Calendar reads it (ms since epoch); the column sorts by it, not the written date. */
    from?: number;
    withinRecordedPeriod?: boolean;
    unplaced?: boolean;
    href?: string;
  } | null;
  /** Why `nextEvent` is null: no upcoming dated event, or the Calendar could not say. */
  nextEventState?: "none" | "unknown";
  runs: readonly LibraryRunEntry[];
  /** The desk's last good book is drawn (C-D3-4). */
  stale?: boolean;
  /** Fields the reply holds no figure for, with the reason it wrote. */
  gaps?: {
    field: string;
    reason: string;
    /** Drawn beside a value: only the note on a "Sector not known" row with no run record. */
    besideValue?: true;
    line?: number;
    source?: { output: string; sha256: string };
  }[];
  /** The selected and latest run dates in both forms, plus every run's ticker and issuer id. */
  searchText?: readonly string[];
};

export type LibrarySortColumn =
  | "issuer"
  | "sectorL1"
  | "sectorL2"
  | "report"
  | "totalLev"
  | "securedLev"
  | "netLev"
  | "intCover"
  | "rating"
  | "nextEvent";

/** Same shape as §1.9.8 `DataTableSort`. */
export type LibrarySort = { column: LibrarySortColumn; direction: "ascending" | "descending" };

export type LibraryFilters = {
  query: string;
  sectorL1: string | null;
  sectorL2: string | null;
  pathway: string | null;
  rating: string | null;
  period: string | null;
  portfolio: string | null;
  watchlist: string | null;
  /** The analyst-view choice (IQ section 6.4); the Library page applies it from the marks reply. */
  analystView: "has" | "needs" | null;
};

export const NO_LIBRARY_FILTERS: LibraryFilters = {
  query: "",
  sectorL1: null,
  sectorL2: null,
  pathway: null,
  rating: null,
  period: null,
  portfolio: null,
  watchlist: null,
  analystView: null,
};

export type LibraryGroup = { l1: string; count: number; rows: readonly LibraryTableRow[] };

export type LibraryDisplayRow =
  | { kind: "group"; id: string; l1: string; count: number; collapsed: boolean }
  | { kind: "issuer"; id: string; row: LibraryTableRow; expanded: boolean }
  | { kind: "runs"; id: string; row: LibraryTableRow; runs: readonly LibraryRunEntry[] };

const UNCLASSIFIED = "Unclassified";
const collator = new Intl.Collator("en", { sensitivity: "base", numeric: true });
const compareText = (a: string, b: string) => collator.compare(a, b);
const compareIso = (a: string, b: string) => (a < b ? -1 : a > b ? 1 : 0);

/**
 * The letter scale of `signal/ai_labels.py` SCALES, each rank also carrying its Moody's grade
 * (Aaa=AAA ... Caa3=CCC-, Ca=CC, C=C); SD and RD share one rank, D follows. Matching is exact on
 * the trimmed, case-sensitive grade.
 */
const RATING_SCALE = [
  ["AAA", "Aaa"],
  ["AA+", "Aa1"],
  ["AA", "Aa2"],
  ["AA-", "Aa3"],
  ["A+", "A1"],
  ["A", "A2"],
  ["A-", "A3"],
  ["BBB+", "Baa1"],
  ["BBB", "Baa2"],
  ["BBB-", "Baa3"],
  ["BB+", "Ba1"],
  ["BB", "Ba2"],
  ["BB-", "Ba3"],
  ["B+", "B1"],
  ["B", "B2"],
  ["B-", "B3"],
  ["CCC+", "Caa1"],
  ["CCC", "Caa2"],
  ["CCC-", "Caa3"],
  ["CC", "Ca"],
  ["C"],
  ["SD", "RD"],
  ["D"],
];
const RATING_RANK = new Map(
  RATING_SCALE.flatMap((labels, rank) => labels.map((label) => [label, rank] as const)),
);

type Comparator = (a: LibraryTableRow, b: LibraryTableRow) => number;

/** A comparator over present values, wrapped so a missing value sorts last in both directions. */
function withMissingLast<T>(
  pick: (row: LibraryTableRow) => T | null,
  compare: (a: T, b: T) => number,
  sign: 1 | -1,
): Comparator {
  return (a, b) => {
    const [x, y] = [pick(a), pick(b)];
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    return sign * compare(x, y);
  };
}

const figureOf = (figure: FigureCell | null) => (figure ? readDecimal(figure.value) : null);

type Decimal = NonNullable<ReturnType<typeof readDecimal>>;

function figureComparator(pick: (row: LibraryTableRow) => FigureCell | null, sign: 1 | -1) {
  return withMissingLast<Decimal>((row) => figureOf(pick(row)), compareDecimal, sign);
}

/**
 * Rank of an index rating as written (O-18: the RV book's "Moody's / S&P" text, e.g.
 * "Caa1 / CCC+"). The text is split on "/", parts trimmed; the rank is the worse (later) rank of
 * the recognised parts, or undefined (off-scale) when none is recognised. Display is unchanged.
 */
function ratingRankOf(text: string): number | undefined {
  const ranks = text
    .split("/")
    .map((part) => RATING_RANK.get(part.trim()))
    .filter((rank): rank is number => rank !== undefined);
  return ranks.length === 0 ? undefined : Math.max(...ranks);
}

function ratingComparator(sign: 1 | -1): Comparator {
  return withMissingLast<string>(
    (row) => row.rating,
    (a, b) => {
      const [x, y] = [ratingRankOf(a), ratingRankOf(b)];
      if (x !== undefined && y !== undefined) return sign * (x - y);
      if (x !== undefined || y !== undefined) return x === undefined ? 1 : -1;
      return compareText(a, b);
    },
    1,
  );
}

function reportComparator(sign: 1 | -1): Comparator {
  return withMissingLast<ReportSummary>(
    (row) => row.latestRun ?? (row.state === "No report published" ? null : row),
    (a, b) =>
      compareIso(a.asOf, b.asOf) ||
      compareText(a.pathway, b.pathway) ||
      compareText(a.period, b.period),
    sign,
  );
}

function comparatorFor({ column, direction }: LibrarySort): Comparator {
  const sign = direction === "ascending" ? 1 : -1;
  switch (column) {
    case "issuer":
      return withMissingLast((row) => row.issuer, compareText, sign);
    case "sectorL1":
      return withMissingLast((row) => row.sectorL1, compareText, sign);
    case "sectorL2":
      return withMissingLast((row) => row.sectorL2, compareText, sign);
    case "report":
      return reportComparator(sign);
    case "totalLev":
      return figureComparator((row) => row.totalLev, sign);
    case "securedLev":
      return figureComparator((row) => row.securedLev, sign);
    case "netLev":
      return figureComparator((row) => row.netLev, sign);
    case "intCover":
      return figureComparator((row) => row.intCover, sign);
    case "rating":
      return ratingComparator(sign);
    case "nextEvent":
      return nextEventComparator(sign);
  }
}

const finiteFrom = (event: NonNullable<LibraryTableRow["nextEvent"]>) =>
  typeof event.from === "number" && Number.isFinite(event.from) ? event.from : null;

/** Rows with finite numeric `from` sort ahead of fallback rows without `from`; within each bucket, order by `from` or written date. */
function nextEventComparator(sign: 1 | -1): Comparator {
  return withMissingLast<NonNullable<LibraryTableRow["nextEvent"]>>(
    (row) => row.nextEvent,
    (a, b) => {
      const aFrom = finiteFrom(a);
      const bFrom = finiteFrom(b);
      if (aFrom !== null && bFrom !== null) {
        const diff = aFrom - bFrom;
        return diff === 0 ? 0 : sign * diff;
      }
      if (aFrom !== null || bFrom !== null) return aFrom !== null ? -1 : 1;
      const dateOrder = compareIso(a.date, b.date);
      return dateOrder === 0 ? 0 : sign * dateOrder;
    },
    1,
  );
}

/** Stable (Array.prototype.sort is stable); descending negates the comparator, so ties keep input order. */
export function sortLibraryRows(
  rows: readonly LibraryTableRow[],
  sort: LibrarySort | null,
): LibraryTableRow[] {
  const copy = [...rows];
  return sort ? copy.sort(comparatorFor(sort)) : copy;
}

function candidateRuns(row: LibraryTableRow): readonly ReportSummary[] {
  return row.latestRun ? [row, row.latestRun] : [row];
}

function sharedQueryFields(row: LibraryTableRow): string[] {
  return [row.issuer, row.sectorL1, row.sectorL2, row.rating, ...(row.searchText ?? [])]
    .filter((field): field is string => field !== null)
    .map((field) => field.toLowerCase());
}

function matchesRunQuery(
  shared: readonly string[],
  run: ReportSummary,
  words: readonly string[],
): boolean {
  if (words.length === 0) return true;
  const haystack = [
    ...shared,
    run.pathway.toLowerCase(),
    run.period.toLowerCase(),
    run.asOf.toLowerCase(),
    asOfDate(run.asOf).toLowerCase(),
  ];
  return words.every((word) => haystack.some((field) => field.includes(word)));
}

const isEqualOrUnset = (filter: string | null, value: string | null) =>
  filter === null || filter === value;

export function filterLibraryRows(
  rows: readonly LibraryTableRow[],
  filters: LibraryFilters,
): LibraryTableRow[] {
  const words = filters.query.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((row) => {
    if (
      !isEqualOrUnset(filters.sectorL1, row.sectorL1) ||
      !isEqualOrUnset(filters.sectorL2, row.sectorL2) ||
      !isEqualOrUnset(filters.rating, row.rating)
    ) {
      return false;
    }
    const shared = words.length === 0 ? [] : sharedQueryFields(row);
    return candidateRuns(row).some(
      (run) =>
        isEqualOrUnset(filters.pathway, run.pathway) &&
        isEqualOrUnset(filters.period, run.period) &&
        matchesRunQuery(shared, run, words),
    );
  });
}

const NOT_KNOWN = "Sector not known";

/** 0 for a named sector, 1 for "Sector not known", 2 for "Unclassified": the last two never sort among the named. */
const sectorRank = (sector: string) => (sector === UNCLASSIFIED ? 2 : sector === NOT_KNOWN ? 1 : 0);

/** Collator order with "Sector not known", then "Unclassified", after every named sector. */
const compareSector = (a: string, b: string, sign: 1 | -1 = 1) =>
  sectorRank(a) - sectorRank(b) || sign * compareText(a, b);

/** Groups run A to Z, or Z to A when the table is sorted by Sector L1 descending; "Sector not known" then "Unclassified" are last either way. */
export function groupLibraryRows(
  rows: readonly LibraryTableRow[],
  direction: LibrarySort["direction"] = "ascending",
): LibraryGroup[] {
  const sign = direction === "descending" ? -1 : 1;
  const byL1 = new Map<string, LibraryTableRow[]>();
  for (const row of rows) {
    const held = byL1.get(row.sectorL1);
    if (held) held.push(row);
    else byL1.set(row.sectorL1, [row]);
  }
  return [...byL1.entries()]
    .sort(([a], [b]) => compareSector(a, b, sign))
    .map(([l1, held]) => ({ l1, count: held.length, rows: held }));
}

export function runsNewestFirst(row: LibraryTableRow): LibraryRunEntry[] {
  return [...row.runs].sort((a, b) => compareIso(b.date, a.date));
}

function issuerRows(row: LibraryTableRow, expanded: boolean): LibraryDisplayRow[] {
  const issuer: LibraryDisplayRow = { kind: "issuer", id: `issuer:${row.id}`, row, expanded };
  if (!expanded) return [issuer];
  return [issuer, { kind: "runs", id: `runs:${row.id}`, row, runs: runsNewestFirst(row) }];
}

export function libraryDisplayRows(
  groups: readonly LibraryGroup[],
  open: { collapsed: ReadonlySet<string>; expanded: ReadonlySet<string> },
): LibraryDisplayRow[] {
  return groups.flatMap((group): LibraryDisplayRow[] => {
    const collapsed = open.collapsed.has(group.l1);
    const head: LibraryDisplayRow = {
      kind: "group",
      id: `group:${group.l1}`,
      l1: group.l1,
      count: group.count,
      collapsed,
    };
    if (collapsed) return [head];
    return [head, ...group.rows.flatMap((row) => issuerRows(row, open.expanded.has(row.id)))];
  });
}

function distinct(values: readonly (string | null)[], compare = compareText): string[] {
  const present = values.filter((value): value is string => value !== null && value !== "");
  return [...new Set(present)].sort(compare);
}

export function libraryFilterChoices(rows: readonly LibraryTableRow[]) {
  return {
    sectorL1: distinct(
      rows.map((row) => row.sectorL1),
      (a, b) => compareSector(a, b),
    ),
    sectorL2: distinct(rows.map((row) => row.sectorL2)),
    pathway: distinct(rows.flatMap((row) => [row.pathway, row.latestRun?.pathway ?? null])),
    rating: distinct(rows.map((row) => row.rating)),
    period: distinct(rows.flatMap((row) => [row.period, row.latestRun?.period ?? null])),
  };
}
