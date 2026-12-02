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

function instrument(issuer, dm) {
  return {
    issuer,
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
      readAt: "2026-12-01T12:00:00+00:00",
      stale: false,
      bands: { leverage: [5.5, 7], cover: [2.5, 2], fcf_debt: [5, 0] },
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
