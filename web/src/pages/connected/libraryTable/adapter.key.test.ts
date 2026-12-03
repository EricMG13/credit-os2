/**
 * Answer key for the Library table adapter (S5 T6a, key-phase-b.md K6a). The implementer does not
 * edit this file. Every expectation is written literally; no production code computes one.
 *
 * Rulings: C-D3-2 (Next event comes from the one reader, `nextDatedEvent`, over the run's calendar
 * payload), C-D3-4 (a "last good" desk draws its sectors and marks the row stale), O-22 / Q1 / Q10
 * (an issuer the RV book does not hold is "Unclassified"; no desk, one notice instead), O-18
 * (Secured lev is Financial foundation's figure, a gap is drawn as a gap, never as zero).
 *
 * Drawn run: `issuerEntry.ts` `selectIssuerEntry` doc comment, "The unfiltered entry prefers a
 * standard assessment: Full or Deep, then Lite, then a custom selection ..., then the latest
 * admitted report". So an issuer with a Lite and a Full standard assessment draws the Full run,
 * whichever is newer.
 *
 * Controller decisions, 2026-12-02:
 * (1) A row's `id` is the issuer group key as `issuerGroups` makes it ("issuer:northbridge").
 * (2) `rv.issuers` is keyed by the raw `issuerKey` ("northbridge").
 * (3) A row's `asOf` is the drawn run's catalogue `date`.
 * (4) A row's next event `href` is asserted by the `/report/<folder>#evidence/` prefix only.
 * (5) Case 1 is `toEqual`: the adapter adds no key beyond the spec; optional fields appear only
 *     where the spec says (`stale`, `gaps`, `nextEventState`, the extra `nextEvent` fields).
 */
import { describe, expect, it } from "vitest";
import type { CatalogueRun, LibraryIndex, LibraryRun } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import type { CalendarPayload } from "./calendarPayload";
import { libraryDesk, libraryTableRows } from "./adapter";

type SecuredLeverage = {
  key: string;
  period: string | null;
  unit: string | null;
  gap?: string;
  value?: string;
  line?: number;
  source?: { output: string; sha256: string };
};
type KeyRun = LibraryRun & { calendar: CalendarPayload; securedLeverage?: SecuredLeverage };
type RvIssuer = {
  sectorL1: string;
  sectorL2?: string;
  indexRating?: string;
  sectorReason?: string;
  ratingReason?: string;
};
type KeyIndex = Omit<LibraryIndex, "workspace"> & {
  workspace: { runs: Record<string, KeyRun> };
  rv?: { desk: string; issuers: Record<string, RvIssuer> };
};

const SHA = "a".repeat(64);
const LEAD_SHA = "b".repeat(64);

const NORTHBRIDGE_EVENT = [
  "2025-03-31",
  "day",
  "2024-11-07",
  "Synthetic note",
  "Scheduled — matures",
  "Filing p.1",
  "Wall",
];
const HISTORICAL_EVENT = [
  "2024-06-30",
  "day",
  "2024-07-01",
  "Notes issued",
  "Historical — Published",
  "Filing p.2",
  "Cost",
];

const GAP = "debt stack gives cumulative leverage by instrument";
const SECURED: SecuredLeverage = {
  key: "secured_leverage",
  period: "FY2024",
  unit: "x",
  gap: GAP,
};

/** The calendar payload of one run (shape of `calendar_payload`), holding the given event rows. */
function calendar(folder: string, asOf: string, ...rows: string[][]): CalendarPayload {
  return {
    folder,
    asOf,
    pathway: "credit_snapshot",
    modules: { "CP-2D": { outputs: [`${folder}/liq.md`], default: `${folder}/liq.md` } },
    outputs: {
      [`${folder}/liq.md`]: {
        id: `${folder}/liq.md`,
        module: "CP-2D",
        sha256: SHA,
        state: { established: true },
        events: [{ table: 20, lane: "Wall", gap: null }],
      },
    },
    handoffs: {
      [SHA]: [
        { heading: "Findings", level: 2, line: 1, blocks: [] },
        {
          heading: "Bottom line",
          level: 3,
          line: 5,
          blocks: [
            { type: "text", line: 6, end: 6, text: "Credit view.\nBasis: filing." } as never,
          ],
        },
        {
          heading: "Events: Wall",
          level: 3,
          line: 19,
          blocks: [
            {
              type: "table",
              line: 20,
              headers: EVENT_HEADERS,
              rows: rows.map((cells, i) => ({ line: 22 + i, cells })),
            },
          ],
        },
      ],
    },
  };
}

type RunSpec = {
  id: string;
  pathway: "credit_snapshot" | "lite_credit_assessment";
  date: string;
  period: string;
  title: string;
  rows?: string[][];
};

function catalogueRun(spec: RunSpec): CatalogueRun {
  return {
    id: spec.id,
    name: "Northbridge Synthetic Group",
    issuer: "Northbridge Synthetic Group",
    title: spec.title,
    date: spec.date,
    sector: "",
    period: spec.period,
    metrics: {
      leverage: {
        value: "2.80",
        unit: "x",
        period: spec.period,
        prior: { value: "3.75", period: "FY23" },
        change: "-0.95",
      },
      net_leverage: {
        value: "2.25",
        unit: "x",
        period: spec.period,
        prior: { value: "3.00", period: "FY23" },
        change: "-0.75",
      },
      coverage: {
        value: "4.00",
        unit: "x",
        period: spec.period,
        prior: { value: "3.20", period: "FY23" },
        change: "0.80",
      },
    },
  };
}

function libraryRun(spec: RunSpec): KeyRun {
  return {
    folder: spec.id,
    issuerKey: "northbridge",
    pathway: spec.pathway,
    publicationVerified: true,
    assessmentScope: "standard",
    publishedAt: `${spec.date}T09:00:00Z`,
    lead: {
      module: "CP-2",
      output: `${spec.id}/CP-2.md`,
      sha256: LEAD_SHA,
      line: 6,
      text: "Leverage is moderate and coverage is adequate.\nBasis: filing.",
    },
    calendar: calendar(spec.id, spec.date, ...(spec.rows ?? [NORTHBRIDGE_EVENT, HISTORICAL_EVENT])),
    securedLeverage: SECURED,
  };
}

function build(specs: RunSpec[], rv?: KeyIndex["rv"]): KeyIndex {
  return {
    catalogue: { real: specs.map(catalogueRun) },
    workspace: { runs: Object.fromEntries(specs.map((s) => [s.id, libraryRun(s)])) },
    ...(rv ? { rv } : {}),
  };
}

const FULL: RunSpec = {
  id: "northbridge-full",
  pathway: "credit_snapshot",
  date: "2025-03-31",
  period: "FY24",
  title: "Full credit assessment",
};

const HELD: RvIssuer = {
  sectorL1: "Communications",
  sectorL2: "Telecommunications",
  indexRating: "B1 / B",
};

const NEXT_EVENT = {
  date: "2025-03-31",
  label: "Synthetic note",
  from: Date.UTC(2025, 2, 31),
  status: "Scheduled — matures",
  withinRecordedPeriod: false,
  unplaced: false,
  href: expect.stringMatching(/^\/report\/northbridge-full#evidence\//) as unknown,
};

const FULL_RUN_ENTRY = {
  id: "northbridge-full",
  date: "2025-03-31",
  pathway: "Full credit assessment",
  period: "FY24",
};

/** The expected row of case 1; cases 2-4 change only what the desk changes. */
const EXPECTED = {
  id: "issuer:northbridge",
  coverageKey: "northbridge",
  issuer: "Northbridge Synthetic Group",
  sectorL1: "Sector not known",
  sectorL2: null,
  pathway: "Full credit assessment",
  period: "FY24",
  state: "Delivered",
  asOf: "2025-03-31",
  totalLev: {
    key: "leverage",
    value: "2.80",
    unit: "x",
    period: "FY24",
    prior: { value: "3.75", period: "FY23" },
    change: "-0.95",
  },
  securedLev: null,
  netLev: {
    key: "net_leverage",
    value: "2.25",
    unit: "x",
    period: "FY24",
    prior: { value: "3.00", period: "FY23" },
    change: "-0.75",
  },
  intCover: {
    key: "coverage",
    value: "4.00",
    unit: "x",
    period: "FY24",
    prior: { value: "3.20", period: "FY23" },
    change: "0.80",
  },
  rating: null,
  nextEvent: NEXT_EVENT,
  runs: [FULL_RUN_ENTRY],
  gaps: [{ field: "securedLev", reason: GAP }],
};

describe("libraryTableRows (K6a)", () => {
  it("1. one Full run, no RV book: the whole row, sector not known, secured gap, next event", () => {
    const index = build([FULL]);
    expect(libraryTableRows(index)).toEqual([EXPECTED]);
    expect(libraryDesk(index)).toBe("absent");
  });

  it("2. a configured desk that does not hold the issuer draws Unclassified, no rating", () => {
    const index = build([FULL], { desk: "configured", issuers: {} });
    expect(libraryTableRows(index)).toEqual([
      { ...EXPECTED, sectorL1: "Unclassified", sectorL2: "Unclassified", rating: null },
    ]);
    expect(libraryDesk(index)).toBe("configured");
  });

  it("3. a configured desk holding the issuer draws its sectors and index rating", () => {
    const index = build([FULL], { desk: "configured", issuers: { northbridge: HELD } });
    expect(libraryTableRows(index)).toEqual([
      {
        ...EXPECTED,
        sectorL1: "Communications",
        sectorL2: "Telecommunications",
        rating: "B1 / B",
      },
    ]);
    expect(libraryDesk(index)).toBe("configured");
  });

  it("4. a last good desk draws the same values and marks the row stale", () => {
    const index = build([FULL], { desk: "last good", issuers: { northbridge: HELD } });
    expect(libraryTableRows(index)).toEqual([
      {
        ...EXPECTED,
        sectorL1: "Communications",
        sectorL2: "Telecommunications",
        rating: "B1 / B",
        stale: true,
      },
    ]);
    expect(libraryDesk(index)).toBe("last good");
  });

  it.each(["not configured", "unreadable"])(
    "4b. a %s desk draws sector not known, no sector L2, no rating, never stale",
    (desk) => {
      const index = build([FULL], { desk, issuers: { northbridge: HELD } });
      expect(libraryTableRows(index)).toEqual([EXPECTED]);
      expect(libraryDesk(index)).toBe(desk);
    },
  );

  it("5. two runs: runs newest first, the Full run is drawn whichever run is newer", () => {
    const lite: RunSpec = {
      id: "northbridge-lite",
      pathway: "lite_credit_assessment",
      date: "2024-09-30",
      period: "FY23",
      title: "Lite credit assessment",
    };
    const LITE_ENTRY = {
      id: "northbridge-lite",
      date: "2024-09-30",
      pathway: "Lite credit assessment",
      period: "FY23",
    };
    // Older Lite, newer Full: the Full run is drawn.
    const [newerFull] = libraryTableRows(build([lite, FULL]));
    expect(newerFull?.pathway).toBe("Full credit assessment");
    expect(newerFull?.period).toBe("FY24");
    expect(newerFull?.asOf).toBe("2025-03-31");
    expect(newerFull?.runs).toEqual([FULL_RUN_ENTRY, LITE_ENTRY]);
    expect(libraryTableRows(build([lite, FULL]))).toHaveLength(1);

    // Older Full, newer Lite: the rule prefers Full, so it is still drawn; runs stay newest first.
    const olderFull: RunSpec = { ...FULL, date: "2024-03-31", period: "FY23" };
    const newerLite: RunSpec = {
      ...lite,
      id: "northbridge-lite-new",
      date: "2025-06-30",
      period: "FY24",
    };
    const [rows] = [libraryTableRows(build([olderFull, newerLite]))];
    expect(rows).toHaveLength(1);
    expect(rows[0]?.pathway).toBe("Full credit assessment");
    expect(rows[0]?.asOf).toBe("2024-03-31");
    expect(rows[0]?.runs).toEqual([
      {
        id: "northbridge-lite-new",
        date: "2025-06-30",
        pathway: "Lite credit assessment",
        period: "FY24",
      },
      {
        id: "northbridge-full",
        date: "2024-03-31",
        pathway: "Full credit assessment",
        period: "FY23",
      },
    ]);
  });

  // K6a amendment 2026-12-02 (issuer is the display name): in the real catalogue `issuer` is the
  // ticker or upper-cased id and `name` is the display name; the Issuer column draws `name`.
  it("7. the row's issuer is the drawn run's name, not its catalogue issuer id", () => {
    const index = build([FULL]);
    const [entry] = index.catalogue.real;
    if (entry) entry.issuer = "NORTHBRIDGE-SYNTHETIC-GROUP";
    expect(libraryTableRows(index)).toEqual([EXPECTED]);
  });

  // K6a amendment 2026-12-02 (Secured lev source, T5c): the reply's line and source pass through.
  it("8. a Secured lev gap with a line and source carries both on its gaps entry", () => {
    const index = build([FULL]);
    const [run] = Object.values(index.workspace.runs);
    if (run) {
      run.securedLeverage = { ...SECURED, line: 210, source: { output: "cp1", sha256: "s1" } };
    }
    expect(libraryTableRows(index)).toEqual([
      {
        ...EXPECTED,
        gaps: [
          {
            field: "securedLev",
            reason: GAP,
            line: 210,
            source: { output: "cp1", sha256: "s1" },
          },
        ],
      },
    ]);
  });

  it("9. a supplied Secured lev value carries its line and source on the figure", () => {
    const index = build([FULL]);
    const [run] = Object.values(index.workspace.runs);
    if (run) {
      run.securedLeverage = {
        key: "secured_leverage",
        value: "3.50",
        unit: "x",
        period: "FY2024",
        line: 20,
        source: { output: "cp1", sha256: "s1" },
      };
    }
    expect(libraryTableRows(index)).toEqual([
      {
        ...EXPECTED,
        gaps: undefined,
        securedLev: {
          key: "secured_leverage",
          value: "3.50",
          unit: "x",
          period: "FY2024",
          line: 20,
          source: { output: "cp1", sha256: "s1" },
        },
      },
    ]);
  });

  // K6a amendment 2026-12-02 (coverageKey, C-S5-RH): "View in Coverage" uses the key Coverage keys
  // the issuer by: the last workspace run record whose folder is the drawn id, its issuerKey,
  // else that folder (react_frontend/coverage.py).
  it("10. two records of the drawn folder: the last record's issuerKey is the coverage key", () => {
    const index = build([FULL]);
    index.workspace.runs = {
      old: { ...libraryRun(FULL), issuerKey: "id:old" },
      acme: { ...libraryRun(FULL), issuerKey: "id:acme" },
    };
    const [row] = libraryTableRows(index);
    expect(row?.coverageKey).toBe("id:acme");
  });

  it("11. a record with no issuerKey: the coverage key is the folder", () => {
    const index = build([FULL]);
    const [key] = Object.keys(index.workspace.runs);
    const run = key ? index.workspace.runs[key] : undefined;
    if (run) delete run.issuerKey;
    const [row] = libraryTableRows(index);
    expect(row?.coverageKey).toBe("northbridge-full");
  });

  it("6. a run whose calendar has only a Historical row has no next event, state none", () => {
    const index = build([{ ...FULL, rows: [HISTORICAL_EVENT] }]);
    const [row] = libraryTableRows(index);
    expect(row?.nextEvent).toBeNull();
    expect(row?.nextEventState).toBe("none");
    expect(row).toEqual({ ...EXPECTED, nextEvent: null, nextEventState: "none" });
  });
});
