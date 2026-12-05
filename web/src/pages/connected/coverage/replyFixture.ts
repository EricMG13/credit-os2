// Hand-written Coverage replies for the page's tests. Nothing here computes an expected value.
import type { Coverage, Fact, Issuer } from "../coverageData";

export const NET = "cp-1/coverage-data/net-leverage";
const COVER = "cp-1/coverage-data/interest-cover";
export const CASH = "cp-1/coverage-data/cash";
export const UNDRAWN = "cp-1/coverage-data/undrawn-committed-facilities";
export const REVENUE = "cp-1/coverage-data/revenue";
const GROUP = "FY/2024-Q3";
const SHA = "c".repeat(64);
export const READ_AT = "2026-12-01T12:00:00+00:00"; // react_frontend/coverage_market.py readAt, K6 :36

// The RV-book wire shapes of phase-c-plan.md 3.3, written here as plain types so this file does not
// import what C4 adds to coverageData.ts. Until C4, `npm run typecheck` is red on this file (see build).
export type RvToken =
  { text: string; kind: "text" | "number" | "date" } | { missing: true; token?: string };
export type RvSector = {
  l1: string;
  l2: string | null;
  l3: string | null;
  subGroup: string | null;
  source: "bics" | "tab mapping" | "none";
  reason: string | null;
  tab: string | null;
};
export type RvTab = {
  tab: string;
  readAt: string | null;
  stale: boolean;
  headers: Record<string, string>;
  sector: { l1: string; l2: string } | null;
};
export type RvBlockWire = {
  tab: string;
  line: number;
  columns: readonly string[];
  headers: Record<string, string>;
  missing: readonly string[];
  rows: readonly Record<string, RvToken>[];
};
export type RvAverageBlock = RvBlockWire & { sector: { l1: string; l2: string } | null };

const text = (value: string): RvToken => ({ text: value, kind: "text" });
const num = (value: string): RvToken => ({ text: value, kind: "number" });
const day = (value: string): RvToken => ({ text: value, kind: "date" });
/** A dash or an error token is `{missing: true, token}`; a blank cell has no token (K6 :442-448). */
export const gone = (token?: string): RvToken =>
  token === undefined ? { missing: true } : { missing: true, token };

/** One sector entry in the landed seven-key shape (K6 :141-278); the default is a mapped tab's. */
export function sectorEntry(over: Partial<RvSector> = {}): RvSector {
  return {
    l1: "Communications",
    l2: "Telecommunications",
    l3: null,
    subGroup: null,
    source: "tab mapping",
    reason: null,
    tab: "book",
    ...over,
  };
}

/** Canonical header to header as written, for the telecoms tab (telecoms.csv:1; K6 :74-78, :316-327). */
export const RV_HEADERS: Record<string, string> = {
  Company: "Company",
  "Borrower Name": "Borrower Name",
  "Core Business Description": "Core Business Description",
  "Sub-Sector": "Sub-Sector",
  "Sub-Group": "Sub-Group",
  "Public/Private": "Public/Private",
  Bloomberg: "Bloomberg ID",
  FIGI: "FIGI",
  "Loan Type": "Loan Type",
  Ranking: "Ranking",
  Rating: "Ratings",
  Size: "Size ($Mn)",
  Margin: "Margin",
  Maturity: "Maturity",
  Bid: "Bid",
  Ask: "Ask",
  Δ1D: "Δ 1D",
  Δ1W: "Δ 1W",
  Δ1M: "Δ 1M",
  Δ3M: "Δ 3M",
  Δ6M: "Δ 6M",
  Δ1YR: "Δ 1YR",
  ΔYTD: "Δ YTD",
  "Mid YTM": "Mid YTM",
  "Mid 3Y DM": "Mid 3Y DM",
};

/** Cortaar's row as the reply sends it: every cell a value token. tests/fixtures/market-data/telecoms.csv:8 */
export const CORTAAR_RV: Record<string, RvToken> = {
  Company: text("Cortaar"),
  "Borrower Name": text("Cortaar Holdco LLC"),
  "Core Business Description": text("Owns shared wireless infrastructure used by consumers."),
  "Sub-Sector": text("Wireless"),
  "Sub-Group": text("Towers"),
  "Public/Private": text("Public"),
  Bloomberg: text("SYN9291363"),
  FIGI: text("SYN01KMLVDPK"),
  "Loan Type": text("B3"),
  Ranking: text("1L Sr. Secd"),
  Rating: text("B2 / B"),
  Size: num("5225"),
  Margin: num("375"),
  Maturity: day("2030-11-15"), // written 15-Nov-30
  Bid: num("98.75"),
  Ask: num("99.5"),
  Δ1D: num("0"), // a supplied zero is a number, not missing
  Δ1W: num("-0.0625"),
  Δ1M: gone("#N/A N/A"),
  Δ3M: num("1"),
  Δ6M: num("0.1875"),
  Δ1YR: num("2"),
  ΔYTD: num("0.8125"),
  "Mid YTM": num("7.8"),
  "Mid 3Y DM": num("418"),
};

type Kind = "text" | "number" | "date";
/** Cells written as the CSV has them ("-" is a dash, so missing with its token); dates already ISO. */
function blockRows(
  columns: readonly string[],
  kinds: readonly Kind[],
  rows: readonly (readonly string[])[],
): Record<string, RvToken>[] {
  return rows.map((cells) =>
    Object.fromEntries(
      columns.map((column, at): [string, RvToken] => {
        const cell = cells[at] ?? "";
        const kind = kinds[at] ?? "text";
        return [column, cell === "-" ? gone("-") : { text: cell, kind }];
      }),
    ),
  );
}

const INDEX_COLUMNS = [
  "Index",
  "Index ID",
  "Market Value ($Bn)",
  "Avg Price",
  "Δ1D",
  "Δ1W",
  "Δ1M",
  "Δ3M",
  "Δ6M",
  "Δ1YR",
  "ΔYTD",
  "YTM",
  "3Y DM",
];
const INDEX_WRITTEN = [
  "Index",
  "Index ID",
  "Market Value ($Bn)",
  "Avg Price",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "YTM",
  "3Y DM",
];
/** tests/fixtures/market-data/index-statistics.csv:1-5 (header, then four index rows). */
export const INDEX_BLOCK: RvBlockWire = {
  tab: "index-statistics",
  line: 1,
  columns: INDEX_COLUMNS,
  headers: Object.fromEntries(INDEX_COLUMNS.map((c, at) => [c, INDEX_WRITTEN[at] ?? c])),
  missing: [],
  rows: blockRows(
    INDEX_COLUMNS,
    ["text", "text", ...Array<Kind>(11).fill("number")],
    [
      // index-statistics.csv:2
      [
        "Synthetic Leveraged Loan Index: Ba",
        "SYNIDX01",
        "342.7",
        "99.17",
        "-0.0625",
        "0.0625",
        "-0.1875",
        "-0.3125",
        "-0.3125",
        "-0.25",
        "0.9375",
        "5.9",
        "240",
      ],
      // index-statistics.csv:3 (Avg Price keeps its zero; Δ 1D is a supplied zero)
      [
        "Synthetic Leveraged Loan Index: Ba/B",
        "SYNIDX02",
        "1309.2",
        "97.10",
        "0",
        "-0.125",
        "-0.1875",
        "0.25",
        "-0.5",
        "0.1875",
        "-0.6875",
        "7.4",
        "407",
      ],
      // index-statistics.csv:4
      [
        "Synthetic Leveraged Loan Index: B",
        "SYNIDX03",
        "987.9",
        "96.05",
        "0",
        "-0.125",
        "0.1875",
        "-0.0625",
        "-0.5",
        "-0.1875",
        "0.1875",
        "8.0",
        "470",
      ],
      // index-statistics.csv:5
      [
        "Synthetic Leveraged Loan Index: Caa",
        "SYNIDX04",
        "89.2",
        "76.44",
        "0",
        "-0.375",
        "0.5625",
        "-0.9375",
        "-1.125",
        "3",
        "-2.1875",
        "18.3",
        "1527",
      ],
    ],
  ),
};

const AVERAGE_COLUMNS = [
  "Rating",
  "# Issuers",
  "Size",
  "Margin",
  "Maturity",
  "Bid",
  "Ask",
  "Δ1D",
  "Δ1W",
  "Δ1M",
  "Δ3M",
  "Δ6M",
  "Δ1YR",
  "ΔYTD",
  "Mid YTM",
  "Mid 3Y DM",
];
const AVERAGE_WRITTEN = [
  "Rating",
  "# Issuers",
  "Size ($Mn)",
  "Margin",
  "Maturity",
  "Bid",
  "Ask",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "Mid YTM",
  "Mid 3Y DM",
];
/** tests/fixtures/market-data/telecoms-ratings-average.csv:1-10 (header, then nine rating buckets). A block on a tab of its own, so unmapped. */
export const TELECOMS_AVERAGE_BLOCK: RvAverageBlock = {
  tab: "telecoms-ratings-average",
  line: 1,
  columns: AVERAGE_COLUMNS,
  headers: Object.fromEntries(AVERAGE_COLUMNS.map((c, at) => [c, AVERAGE_WRITTEN[at] ?? c])),
  missing: [],
  sector: null,
  rows: blockRows(
    AVERAGE_COLUMNS,
    ["text", "number", "number", "number", "date", ...Array<Kind>(11).fill("number")],
    [
      // telecoms-ratings-average.csv:2 (Maturity written 08-Jul-28)
      [
        "Ba2",
        "1",
        "1870",
        "182.5",
        "2028-07-08",
        "99.13",
        "99.38",
        "0",
        "0.13",
        "-0.31",
        "-0.06",
        "-0.81",
        "-1.88",
        "1.75",
        "6.1",
        "209",
      ],
      // :3 (05-Aug-30)
      [
        "Ba3",
        "3",
        "4468.33",
        "233.33",
        "2030-08-05",
        "99.42",
        "100.17",
        "0.08",
        "0.16",
        "0.28",
        "0.08",
        "-0.21",
        "0.21",
        "0.52",
        "6.3",
        "240.67",
      ],
      // :4 (08-Jun-31)
      [
        "B1",
        "6",
        "1806.67",
        "275",
        "2031-06-08",
        "99.58",
        "100.13",
        "0.03",
        "-0.01",
        "0.09",
        "-0.23",
        "0.1",
        "0.49",
        "0.5",
        "6.72",
        "284",
      ],
      // :5 (20-Dec-30)
      [
        "B2",
        "11",
        "3529",
        "325.68",
        "2030-12-20",
        "99.5",
        "100.06",
        "0",
        "-0.01",
        "0.17",
        "0.19",
        "-0.31",
        "-0.06",
        "0.25",
        "7.2",
        "332.73",
      ],
      // :6 (14-Feb-30)
      [
        "B3",
        "10",
        "2672.3",
        "397.5",
        "2030-02-14",
        "97.76",
        "98.25",
        "-0.01",
        "-0.08",
        "0.24",
        "0.42",
        "-0.11",
        "0.98",
        "-0.54",
        "8.54",
        "480.3",
      ],
      // :7 (26-Feb-33)
      [
        "Caa1",
        "2",
        "4845",
        "487.5",
        "2033-02-26",
        "75.69",
        "77.25",
        "0",
        "0.09",
        "-0.97",
        "2.19",
        "0.44",
        "0.34",
        "-0.63",
        "12.3",
        "1464",
      ],
      // :8 (11-Aug-29)
      [
        "Caa2",
        "3",
        "3796.67",
        "633.33",
        "2029-08-11",
        "81.46",
        "83.04",
        "-0.29",
        "0.31",
        "0",
        "2.08",
        "0.44",
        "-0.17",
        "2.88",
        "16.17",
        "1372.33",
      ],
      // :9 (no issuers: a supplied zero, then dashes)
      ["Caa3", "0", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-"],
      // :10 (22-Jul-30)
      [
        "WR",
        "1",
        "2875",
        "325",
        "2030-07-22",
        "99.5",
        "99.88",
        "-0.13",
        "0.19",
        "-0.19",
        "0.13",
        "0",
        "1.69",
        "-1.13",
        "7.3",
        "335",
      ],
    ],
  ),
};

export function fact(
  issuer: string,
  field: string,
  text: string,
  unit: string,
  period = "FY2024",
  group: string | null = GROUP,
): Fact {
  return {
    field,
    issuer,
    run: `${issuer}-run`,
    period,
    row: null,
    text,
    at: Number(text),
    unit,
    line: 1,
    output: "o",
    sha256: SHA,
    ...(group ? { group } : {}),
  };
}

type Instrument = NonNullable<Coverage["market"]>["instruments"][number];
export function instrument(
  issuer: string,
  line: number,
  over: Partial<Instrument> = {},
): Instrument {
  return {
    issuer,
    line,
    instrument: `${issuer} ${String(line)}`,
    seniority: "1L",
    seniorityGroup: "1L",
    currency: "USD",
    tab: "book",
    rv: {},
    figi: null,
    maturity: { text: "2030-06-30" },
    tenor: "3 to 5 years",
    ratings: [],
    composite: "B",
    compositeBucket: "B",
    computed: true,
    price: { missing: true },
    size: { text: "500" },
    yield: { missing: true, unit: "%" },
    dm: { missing: true, unit: "bps" },
    spread: { missing: true, unit: "bps" },
    ...over,
  };
}

export type Rating = NonNullable<Coverage["market"]>["issuers"][string];
const NR: Rating = {
  composite: "NR",
  bucket: "NR",
  source: null,
  instrument: null,
  agencies: [],
  unmapped: [],
};

export type Options = {
  instruments?: Instrument[];
  ratings?: Record<string, Rating>;
  sectors?: Record<string, string | null>;
  peers?: Coverage["peers"];
  extraFields?: Coverage["fields"];
  /** The RV book's part of the reply (3.2). Each default is the landed server's shape for a read, fresh desk. */
  rv?: {
    readAt?: string | null;
    stale?: boolean;
    lastError?: string | null;
    /** Default: every issuer on a mapped tab "book" (Communications / Telecommunications). */
    sectors?: Record<string, RvSector>;
    /** Default: every issuer. */
    matched?: readonly string[];
    /** Default: one fresh tab "book". */
    tabs?: readonly RvTab[];
    /** Default: the telecoms ratings average (INDEX and average values are the CSVs'). */
    sectorAverages?: readonly RvAverageBlock[];
    /** Default: the index-statistics block. */
    indexStatistics?: readonly RvBlockWire[];
  };
};

/**
 * One period group (FY, Q3-24) holding every key; one run per issuer.
 * The market object carries the landed RV keys of 3.2 (`lastError`, `sectors`, `matched`, `tabs`,
 * `sectorAverages`, `indexStatistics`). Until C4 adds them to `Coverage`, `npm run typecheck` is red
 * here: TS2353 on the market object literal for those six names, and TS2353 in `instrument()` for
 * `tab`, `rv` and `figi`.
 */
export function build(keys: string[], facts: Fact[], options: Options = {}): Coverage {
  const issuers: Issuer[] = keys.map((key) => ({
    key,
    name: `Issuer ${key.toUpperCase()}`,
    sector:
      options.sectors && key in options.sectors ? (options.sectors[key] ?? null) : "Aerospace",
    runs: [
      {
        key: `${key}-run`,
        folder: `${key}-folder`,
        asOf: "2024-09-30",
        pathway: "p",
        pathwayTitle: "Full credit assessment",
        cells: {},
        other: [],
      },
    ],
  }));
  const field = (id: string, module: string, label: string) => ({
    id,
    module,
    group: "Coverage data",
    label,
    kind: "number" as const,
    series: "period" as const,
  });
  return {
    columns: [],
    issuers,
    fields: [
      field(NET, "CP-1", "net leverage"),
      field(COVER, "CP-1", "interest cover"),
      field(REVENUE, "CP-1", "revenue"),
      field(CASH, "CP-1", "cash"),
      field(UNDRAWN, "CP-1", "undrawn committed facilities"),
      field("cp-2a/coverage-data/fcf-debt", "CP-2A", "FCF / debt"),
      ...(options.extraFields ?? []),
    ],
    facts,
    periodGroups: {
      groups: [
        {
          id: GROUP,
          kind: "FY",
          year: 2024,
          quarter: 3,
          label: `FY · Q3-24 (${String(keys.length)} issuers)`,
          issuerCount: keys.length,
          members: keys.map((key) => ({
            issuer: key,
            name: `Issuer ${key.toUpperCase()}`,
            period: "FY2024",
            end: "2024-09-30",
          })),
        },
      ],
      leftOut: [],
      opens: GROUP,
    },
    market: {
      readAt: options.rv?.readAt === undefined ? READ_AT : options.rv.readAt,
      stale: options.rv?.stale ?? false,
      lastError: options.rv?.lastError ?? null,
      bands: { leverage: [5.5, 7], cover: [2.5, 2], fcf_debt: [5, 0] },
      instruments: options.instruments ?? [],
      issuers: Object.fromEntries(keys.map((key) => [key, options.ratings?.[key] ?? NR])),
      sectors: options.rv?.sectors ?? Object.fromEntries(keys.map((key) => [key, sectorEntry()])),
      matched: options.rv?.matched ?? keys,
      tabs: options.rv?.tabs ?? [
        {
          tab: "book",
          readAt: READ_AT,
          stale: false,
          headers: RV_HEADERS,
          sector: { l1: "Communications", l2: "Telecommunications" },
        },
      ],
      sectorAverages: options.rv?.sectorAverages ?? [TELECOMS_AVERAGE_BLOCK],
      indexStatistics: options.rv?.indexStatistics ?? [INDEX_BLOCK],
    },
    peers: options.peers ?? {},
  };
}
