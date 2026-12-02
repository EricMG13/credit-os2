// Hand-written Coverage replies for the page's tests. Nothing here computes an expected value.
import type { Coverage, Fact, Issuer } from "../coverageData";

export const NET = "cp-1/coverage-data/net-leverage";
const COVER = "cp-1/coverage-data/interest-cover";
export const CASH = "cp-1/coverage-data/cash";
export const UNDRAWN = "cp-1/coverage-data/undrawn-committed-facilities";
export const REVENUE = "cp-1/coverage-data/revenue";
const GROUP = "FY/2024-Q3";
const SHA = "c".repeat(64);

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
};

/** One period group (FY, Q3-24) holding every key; one run per issuer. */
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
      readAt: "2026-12-01T12:00:00+00:00",
      stale: false,
      bands: { leverage: [5.5, 7], cover: [2.5, 2], fcf_debt: [5, 0] },
      instruments: options.instruments ?? [],
      issuers: Object.fromEntries(keys.map((key) => [key, options.ratings?.[key] ?? NR])),
    },
    peers: options.peers ?? {},
  };
}
