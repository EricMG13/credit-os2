// S6-B0c: the many-issuer Coverage reply for the rendered checks. Self-contained: every value is
// written out here (no production code, no provider, no paid run).
//
//   as a fixture:   node docs/design/preview/check-render.cjs --widths 1440,1280,1024 --out <dir> \
//                     --fixture docs/design/preview/coverage-fixture.cjs "/coverage"
//   in a script:    const { reply } = require("./coverage-fixture.cjs"); reply(realReply)
//
// Built from the T5 probe's reply (ten issuers a..j named `Issuer <K> Holdings International
// Limited`, six fields, FY2024 figure `(i + 1) * (j + 1) / 2`) with the four additions of
// `.superpowers/sdd/s6-coverage/phase-b-s2-plan.md` section 6.9:
//   1. issuer j has no cash figure (its Liquidity cell is the gap);
//   2. FY2023 figures for a, in no group: net leverage 1.25 x (FY2024 is 0.5, so the badge reads
//      "-0.75x YoY") and interest cover 0.20 x (FY2024 is 1, so "+0.80x YoY");
//   3. instruments for a..e, DM 100, 300, 200, 400, 500 bps;
//   4. leftOut: y and z "end date not stated" (period null), k "period kind not recognised"
//      (period FY2024); y, z and k are issuers in no group.
//   5. (S6-C1b, M3) gross and secured leverage, written out by hand, never by the index rule:
//      two fields after the six (CP-1, unit x); gross FY2024 a..j 0.75, 1.25 ... 5.25 (all under
//      the leverage band's warm bound 5.5, so "no other figure is in a band" holds); gross FY2023
//      for a, in no group, 1.70 (badge "-0.95x YoY", better); secured FY2024 a..g 0.25 ... 1.75 and
//      FY2023 for a, in no group, 0.50 (badge "-0.25x YoY", tone none); secured FY2024 for h and i
//      a stated gap ("Not supplied: debt stack gives cumulative leverage by instrument", at null,
//      gap true, a reason); secured for j no fact at all.
//   6. (S6-C5c, phase-c-plan.md 3.2 and 6.2) the landed market keys of the RV book's reply:
//      `lastError`, `sectors`, `matched`, `tabs`, `sectorAverages` and `indexStatistics`, and
//      `tab`, `rv` and `figi` on each instrument. The values are copied from
//      `tests/fixtures/market-data/index-statistics.csv` and `telecoms-ratings-average.csv` (the
//      CSV text is embedded verbatim below) and, for the instruments' RV cells, from
//      `telecoms.csv`'s header row. Instruments keep `currency: "USD"` (so a market-group mark
//      stays), and `dm` stays as change 3 wrote it. Issuer b's instrument has a not-supplied
//      "Δ1M" cell (`#N/A N/A`, as `telecoms.csv:8` writes Cortaar's); issuer c's carries the
//      OpenFIGI flag "name differs" (`src/deploy_workflow/openfigi_check.py:43-47`); issuer d's
//      instrument is on a tab that no sector mapping covers (Unclassified, `source` "none").
// With the default bands (leverage 5.5/7, cover 2.5/2) a's interest cover (1) is in the hot band
// and b's (2) in the warm band; no other figure is in a band.
"use strict";

const GROUP = "FY/2024-Q3";
const SHA = "c".repeat(64);
const KEYS = "abcdefghij".split("");
const FIELDS = [
  "cp-1/coverage-data/net-leverage",
  "cp-1/coverage-data/interest-cover",
  "cp-1/coverage-data/revenue",
  "cp-1/coverage-data/cash",
  "cp-1/coverage-data/undrawn-committed-facilities",
  "cp-2a/coverage-data/fcf-debt",
  "cp-1/coverage-data/gross-leverage", // change 5
  "cp-1/coverage-data/secured-leverage", // change 5
];
const LABELS = [
  "net leverage",
  "interest cover",
  "revenue",
  "cash",
  "undrawn committed facilities",
  "FCF / debt",
  "gross leverage",
  "secured leverage",
];
const CASH = FIELDS[3];
const GROSS = FIELDS[6];
const SECURED = FIELDS[7];
// change 5: written out, not derived from the index rule
const GROSS_2024 = [
  "0.75",
  "1.25",
  "1.75",
  "2.25",
  "2.75",
  "3.25",
  "3.75",
  "4.25",
  "4.75",
  "5.25",
];
const SECURED_2024 = ["0.25", "0.50", "0.75", "1.00", "1.25", "1.50", "1.75"];
const GAP_REASON = "debt stack gives cumulative leverage by instrument";
const DM = { a: "100", b: "300", c: "200", d: "400", e: "500" };

const longName = (key) =>
  `Issuer ${key.toUpperCase()} Holdings International Limited`;
const shortName = (key) => `Issuer ${key.toUpperCase()}`;
const run = (key) => ({
  key: `${key}-run`,
  folder: `${key}-folder`,
  asOf: "2024-09-30",
  pathway: "p",
  pathwayTitle: "Full credit assessment",
  cells: {},
  other: [],
});

function fact(issuer, field, text, unit, period, group) {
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

// ---- change 6: the RV book's part of the reply (shapes: phase-c-plan.md 3.2; K6)
const READ_AT = "2026-12-01T12:00:00+00:00"; // react_frontend/coverage_market.py readAt, K6 :36
const text = (value) => ({ text: value, kind: "text" });
const num = (value) => ({ text: value, kind: "number" });
const gone = (token) =>
  token === undefined ? { missing: true } : { missing: true, token };
const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
/** "08-Jul-28" (as the CSV writes a date) to ISO "2028-07-08". */
const isoDay = (written) => {
  const [d, m, y] = written.split("-");
  return `20${y}-${String(MONTHS.indexOf(m) + 1).padStart(2, "0")}-${d}`;
};

// tests/fixtures/market-data/index-statistics.csv, verbatim
const INDEX_CSV = `Index,Index ID,Market Value ($Bn),Avg Price,Δ 1D,Δ 1W,Δ 1M,Δ 3M,Δ 6M,Δ 1YR,Δ YTD,YTM,3Y DM
Synthetic Leveraged Loan Index: Ba,SYNIDX01,342.7,99.17,-0.0625,0.0625,-0.1875,-0.3125,-0.3125,-0.25,0.9375,5.9,240
Synthetic Leveraged Loan Index: Ba/B,SYNIDX02,1309.2,97.10,0,-0.125,-0.1875,0.25,-0.5,0.1875,-0.6875,7.4,407
Synthetic Leveraged Loan Index: B,SYNIDX03,987.9,96.05,0,-0.125,0.1875,-0.0625,-0.5,-0.1875,0.1875,8.0,470
Synthetic Leveraged Loan Index: Caa,SYNIDX04,89.2,76.44,0,-0.375,0.5625,-0.9375,-1.125,3,-2.1875,18.3,1527
`;
// tests/fixtures/market-data/telecoms-ratings-average.csv, verbatim
const AVERAGE_CSV = `Rating,# Issuers,Size ($Mn),Margin,Maturity,Bid,Ask,Δ 1D,Δ 1W,Δ 1M,Δ 3M,Δ 6M,Δ 1YR,Δ YTD,Mid YTM,Mid 3Y DM
Ba2,1,1870,182.5,08-Jul-28,99.13,99.38,0,0.13,-0.31,-0.06,-0.81,-1.88,1.75,6.1,209
Ba3,3,4468.33,233.33,05-Aug-30,99.42,100.17,0.08,0.16,0.28,0.08,-0.21,0.21,0.52,6.3,240.67
B1,6,1806.67,275,08-Jun-31,99.58,100.13,0.03,-0.01,0.09,-0.23,0.1,0.49,0.5,6.72,284
B2,11,3529,325.68,20-Dec-30,99.5,100.06,0,-0.01,0.17,0.19,-0.31,-0.06,0.25,7.2,332.73
B3,10,2672.3,397.5,14-Feb-30,97.76,98.25,-0.01,-0.08,0.24,0.42,-0.11,0.98,-0.54,8.54,480.3
Caa1,2,4845,487.5,26-Feb-33,75.69,77.25,0,0.09,-0.97,2.19,0.44,0.34,-0.63,12.3,1464
Caa2,3,3796.67,633.33,11-Aug-29,81.46,83.04,-0.29,0.31,0,2.08,0.44,-0.17,2.88,16.17,1372.33
Caa3,0,-,-,-,-,-,-,-,-,-,-,-,-,-,-
WR,1,2875,325,22-Jul-30,99.5,99.88,-0.13,0.19,-0.19,0.13,0,1.69,-1.13,7.3,335
`;

/** A block as `market.indexStatistics[i]` and `market.sectorAverages[i]` send it (cm:393-401). */
function block(tab, csv, canonical, kinds) {
  const [head, ...lines] = csv.trim().split("\n");
  const written = head.split(",");
  return {
    tab,
    line: 1,
    columns: canonical,
    headers: Object.fromEntries(canonical.map((c, at) => [c, written[at]])),
    missing: [],
    rows: lines.map((line) =>
      Object.fromEntries(
        line
          .split(",")
          .map((cell, at) => [
            canonical[at],
            cell === "-"
              ? gone("-")
              : {
                  text: kinds[at] === "date" ? isoDay(cell) : cell,
                  kind: kinds[at],
                },
          ]),
      ),
    ),
  };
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
const INDEX_BLOCK = block("index-statistics", INDEX_CSV, INDEX_COLUMNS, [
  "text",
  "text",
  ...Array(11).fill("number"),
]);
// a block on a tab of its own, so no sector is mapped to it (K6 :391-399)
const AVERAGE_BLOCK = {
  ...block("telecoms-ratings-average", AVERAGE_CSV, AVERAGE_COLUMNS, [
    "text",
    "number",
    "number",
    "number",
    "date",
    ...Array(11).fill("number"),
  ]),
  sector: null,
};
// telecoms.csv:1, canonical header to header as written (K6 :316-327)
const RV_HEADERS = {
  Rating: "Ratings",
  Size: "Size ($Mn)",
  Δ1M: "Δ 1M",
  "Mid 3Y DM": "Mid 3Y DM",
};
const MAPPED = { l1: "Communications", l2: "Telecommunications" };

/** The landed seven-key `market.sectors` entry (cm:373-390; K6 :141-278). */
const sector = (over) => ({
  l1: "Communications",
  l2: "Telecommunications",
  l3: null,
  subGroup: null,
  source: "tab mapping",
  reason: null,
  tab: "telecoms",
  ...over,
});
const NO_ROW = {
  l1: "Unclassified",
  l2: null,
  l3: null,
  subGroup: null,
  source: "none",
  reason: "no RV book row",
  tab: null,
};
const SECTORS = {
  a: sector({ l3: "Cable", subGroup: "Broadband" }),
  b: sector({ l3: "Wireless", subGroup: "Towers" }),
  c: sector({ l2: "Media", source: "bics" }),
  // matched on a tab no mapping covers: Unclassified with no reason (K6 :52-60 for the mapped shape)
  d: {
    l1: "Unclassified",
    l2: null,
    l3: "Cable",
    subGroup: null,
    source: "none",
    reason: null,
    tab: "software",
  },
  e: sector(),
};
const MATCHED = Object.keys(SECTORS);
// each instrument's RV cells (keys canonical); b's "Δ1M" is a not-supplied cell (telecoms.csv:8 writes #N/A N/A)
const RV_DELTA = {
  a: num("-0.5"),
  b: gone("#N/A N/A"),
  c: num("0.25"),
  d: num("0"),
  e: num("1"),
};
const FIGI = {
  a: { flags: [], failure: null },
  c: { flags: ["name differs"], failure: null },
};

function instrument(issuer, dm) {
  return {
    issuer,
    tab: issuer === "d" ? "software" : "telecoms", // change 6
    rv: {
      Rating: text("B2 / B"),
      Size: num("500"),
      Δ1M: RV_DELTA[issuer],
      "Mid 3Y DM": num(dm),
    },
    figi: FIGI[issuer] ?? null,
    line: 1,
    instrument: `${issuer} 1`,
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
    dm: { text: dm, unit: "bps" },
    spread: { missing: true, unit: "bps" },
  };
}

function reply(real) {
  const facts = [];
  KEYS.forEach((key, i) =>
    FIELDS.slice(0, 6).forEach((field, j) => {
      if (key === "j" && field === CASH) return; // change 1: no cash figure for j
      const unit = j < 2 || j === 5 ? "x" : "USD millions";
      facts.push(
        fact(
          key,
          field,
          String(((i + 1) * (j + 1)) / 2),
          unit,
          "FY2024",
          GROUP,
        ),
      );
    }),
  );
  // change 2: a's earlier figures, in no period group
  facts.push(fact("a", FIELDS[0], "1.25", "x", "FY2023", null));
  facts.push(fact("a", FIELDS[1], "0.20", "x", "FY2023", null));
  // change 5
  KEYS.forEach((key, i) => {
    facts.push(fact(key, GROSS, GROSS_2024[i], "x", "FY2024", GROUP));
    if (i < SECURED_2024.length) {
      facts.push(fact(key, SECURED, SECURED_2024[i], "x", "FY2024", GROUP));
    } else if (key === "h" || key === "i") {
      facts.push({
        ...fact(
          key,
          SECURED,
          `Not supplied: ${GAP_REASON}`,
          "x",
          "FY2024",
          GROUP,
        ),
        at: null,
        gap: true,
        reason: GAP_REASON,
      });
    }
  });
  facts.push(fact("a", GROSS, "1.70", "x", "FY2023", null));
  facts.push(fact("a", SECURED, "0.50", "x", "FY2023", null));
  const left = ["y", "z", "k"];
  return {
    ...real,
    issuers: [
      ...KEYS.map((key) => ({
        key,
        name: longName(key),
        sector: "Aerospace",
        runs: [run(key)],
      })),
      ...left.map((key) => ({
        key,
        name: shortName(key),
        sector: "Aerospace",
        runs: [run(key)],
      })),
    ],
    fields: FIELDS.map((id, j) => ({
      id,
      module: id.startsWith("cp-2a") ? "CP-2A" : "CP-1",
      group: "Coverage data",
      label: LABELS[j],
      kind: "number",
      series: "period",
    })),
    facts,
    periodGroups: {
      groups: [
        {
          id: GROUP,
          kind: "FY",
          year: 2024,
          quarter: 3,
          label: `FY · Q3-24 (${String(KEYS.length)} issuers)`,
          issuerCount: KEYS.length,
          members: KEYS.map((key) => ({
            issuer: key,
            name: longName(key),
            period: "FY2024",
            end: "2024-09-30",
          })),
        },
      ],
      // change 4
      leftOut: [
        {
          issuer: "y",
          name: "Issuer Y",
          period: null,
          reason: "end date not stated",
        },
        {
          issuer: "z",
          name: "Issuer Z",
          period: null,
          reason: "end date not stated",
        },
        {
          issuer: "k",
          name: "Issuer K",
          period: "FY2024",
          reason: "period kind not recognised",
        },
      ],
      opens: GROUP,
    },
    market: {
      readAt: READ_AT,
      stale: false,
      lastError: null,
      bands: { leverage: [5.5, 7], cover: [2.5, 2], fcf_debt: [5, 0] },
      // change 6
      sectors: Object.fromEntries(
        [...KEYS, "y", "z", "k"].map((key) => [key, SECTORS[key] ?? NO_ROW]),
      ),
      matched: MATCHED,
      tabs: [
        {
          tab: "telecoms",
          readAt: READ_AT,
          stale: false,
          headers: RV_HEADERS,
          sector: MAPPED,
        },
        {
          tab: "software",
          readAt: READ_AT,
          stale: false,
          headers: RV_HEADERS,
          sector: null,
        },
      ],
      sectorAverages: [AVERAGE_BLOCK],
      indexStatistics: [INDEX_BLOCK],
      // change 3
      instruments: Object.entries(DM).map(([key, dm]) => instrument(key, dm)),
      issuers: Object.fromEntries(
        KEYS.map((key, index) => [
          key,
          {
            composite: "NR",
            bucket: "NR",
            source: null,
            instrument: null,
            // an agency rating with a date, so K1-B sees an agency cell (B1b review S-M1)
            agencies:
              index === 0
                ? [{ agency: "Moody's", rating: "B1", date: "2026-06-27" }]
                : [],
            unmapped: [],
          },
        ]),
      ),
    },
    peers: {},
  };
}

const SCREENS = "/connected/screens";

/**
 * `(url, json) => json` for `check-render.cjs --fixture`: the Coverage reply is replaced, and the
 * saved-screens list is answered as empty.
 *
 * S6-Q39 / T20: the proof server answers `/connected/screens` with the designed 404
 * (`{"error": "Saved screens are unavailable here."}`), which Chromium logs as a console error that
 * check-render counts. The 200 with an empty list below stands in for a screens service that has no
 * saved screens; it does not hide the designed 404. Only the exact pathname matches, never
 * `/connected/screens/<id>` or a `links` path.
 */
function fixture(url, json) {
  const { pathname } = new URL(url);
  if (pathname === SCREENS) return { screens: [] };
  return pathname === "/connected/coverage" ? reply(json) : json;
}

/** `(url, status) => number` for check-render's `fixture.status` (S6-Q39, T20): 200 for the list. */
function status(url, original) {
  return new URL(url).pathname === SCREENS ? 200 : original;
}

module.exports = fixture;
module.exports.status = status;
module.exports.reply = reply;
