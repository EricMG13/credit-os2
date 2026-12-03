// T15 answer key (controller-owned; C-D5-2 (c), C-D6, C-D6-4). The rule: docs/superpowers/specs/2026-11-30-redo-redesign.md
// section 1.9.2, "The direction rule". Every expected value below is a literal from that section or from the T15
// brief, never read from running the code. Do not edit, weaken, skip or re-word.
//
// The single table source the implementation must export, from `./directionRule` (web/src/pages/connected/directionRule.ts):
//
//   export interface DirectionRule {
//     direction: "lower" | "higher";
//     endpointRule: boolean; // true only for the three multiples: both endpoints read, neither below zero
//     keys: string[]; // every tone() key of the row
//     fields: string[]; // every Coverage field id of the row (module ids and typed ids), [] for none
//   }
//   export const DIRECTION_RULES: readonly DirectionRule[]; // the 15 rows of section 1.9.2, in any order
import { describe, expect, it } from "vitest";
import { changeTrend, DIRECTION, TYPED_DIRECTION } from "./coverage/direction";
import { deltaOf, deltaTone, groupOf, rowsOf, type Delta } from "./coverage/model";
import { build, fact } from "./coverage/replyFixture";
import { DIRECTION_RULES, slug } from "./directionRule";
import { exactDifference, movedColour, tone } from "./signal";

type Tone = "better" | "worse" | "flat" | "none";

// A. tone(key, change, current, prior): [key, change, current, prior, expected]; `undefined` is an omitted argument.
const A: readonly [string, string, string | null | undefined, string | null | undefined, Tone][] = [
  ["net_leverage", "-0.75", "2.25", "3.00", "better"],
  ["net_leverage", "0.50", "0.50", "0.00", "worse"],
  ["leverage", "-0.50", "0.00", "0.50", "better"],
  ["leverage", "0.00", "0.00", "0.00", "flat"],
  ["net_leverage", "-0.86", "-1.36", "-0.50", "none"],
  ["net_leverage", "-2.00", "-0.50", "1.50", "none"],
  ["net_leverage", "2.00", "1.50", "-0.50", "none"],
  ["leverage", "0.00", "-1.00", "-1.00", "none"],
  ["leverage", "-0.50", "0.75", " ", "none"],
  ["leverage", "-0.50", "unknown", "0.75", "none"],
  ["leverage", "-0.50", "0.75", null, "none"],
  ["leverage", "-0.3", undefined, undefined, "better"],
  ["coverage", "0.50", "-0.20", "-0.70", "none"],
  ["interestCover", "-0.50", "-1.00", "-0.50", "none"],
  ["coverage", "2.50", "2.00", "-0.50", "none"],
  ["coverage", "-2.50", "-0.50", "2.00", "none"],
  ["coverage", "0.00", "-0.20", "-0.20", "none"],
  ["coverage", "0.50", "0.50", "0.00", "better"],
  ["coverage", "0.50", "2.50", "2.00", "better"],
  ["coverage", "0.50", "0.50", " ", "none"],
  ["coverage", "0.5", undefined, undefined, "better"],
  ["committed_resources", "10", undefined, undefined, "better"],
  ["committed_resources", "-10", undefined, undefined, "worse"],
  ["committed_resources", "0", undefined, undefined, "flat"],
  ["covenant_headroom", "0.5", undefined, undefined, "better"],
  ["covenant_headroom", "-0.5", undefined, undefined, "worse"],
  ["covenant_headroom", "0.3", "-0.2", "-0.5", "better"],
  ["trigger_headroom", "1", undefined, undefined, "better"],
  ["trigger_headroom", "-1", undefined, undefined, "worse"],
  ["added_interest", "-5", "-2", "3", "better"],
  ["net_debt", "-50", "-100", "-50", "better"],
  ["adjusted_ebitda", "30", "-20", "-50", "better"],
  ["reported_ebitda", "30", "-20", "-50", "better"],
  ["reported_ebitda", "-20", undefined, undefined, "worse"],
  ["ebitda_margin", "1.2", undefined, undefined, "better"],
  ["ebitda_margin", "-1.2", undefined, undefined, "worse"],
  ["cash", "5", undefined, undefined, "none"],
  ["margin", "5", undefined, undefined, "none"],
  ["secured_leverage", "5", undefined, undefined, "none"],
  ["constructor", "5", undefined, undefined, "none"],
  ["leverage", "n.a.", "1", "2", "none"],
];

describe("A: tone(key, change, current, prior) follows the direction rule", () => {
  it.each(A)("tone(%s, %s, %s, %s) is %s", (key, change, current, prior, expected) => {
    expect(tone(key, change, current, prior)).toBe(expected);
  });
});

// B. Badge and Trend agree. [field, key, prior, current, tone, changeTrend word (undefined: null)]
const B: readonly [string, string, string, string, Tone, string][] = [
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "3.00", "2.25", "better", "better"],
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "0.00", "0.50", "worse", "worse"],
  ["cp-1/coverage-data/net-leverage", "net_leverage", "1", "0", "better", "better"],
  ["cp-1/leverage/total-debt-ebitda", "leverage", "0.50", "0.00", "better", "better"],
  ["cp-1/coverage-data/gross-leverage", "leverage", "2.80", "3.10", "worse", "worse"],
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "-0.50", "1.50", "none", "up"],
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "1.50", "-0.50", "none", "down"],
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "-1.00", "-1.00", "none", "no change"],
  ["cp-1/leverage/net-debt-ebitda", "net_leverage", "2.00", "2.00", "flat", "no change"],
  ["cp-1/interest-cover/ebitda-cash-interest", "interestCover", "-0.70", "-0.20", "none", "up"],
  ["cp-1/coverage-data/interest-cover", "interestCover", "-0.50", "-1.00", "none", "down"],
  ["cp-1/coverage-data/interest-cover", "interestCover", "-0.50", "2.00", "none", "up"],
  ["cp-1/interest-cover/ebitda-cash-interest", "interestCover", "2.00", "-0.50", "none", "down"],
  ["cp-1/coverage-data/interest-cover", "interestCover", "-1.00", "-1.00", "none", "no change"],
  ["cp-1/coverage-data/interest-cover", "interestCover", "0.00", "0.50", "better", "better"],
  ["cp-1/coverage-data/interest-cover", "interestCover", "2.00", "3.00", "better", "better"],
  ["cp-1/interest-cover/ebitda-cash-interest", "interestCover", "3.00", "2.00", "worse", "worse"],
  ["cp-1/liquidity/undrawn-committed-facilities", "undrawn", "50", "40", "worse", "worse"],
  ["cp-1/revenue-and-ebitda/revenue", "revenue", "100", "120", "better", "better"],
  ["cp-1/coverage-data/ebitda-adjusted", "adjusted_ebitda", "200", "180", "worse", "worse"],
  ["cp-1/revenue-and-ebitda/adjusted-ebitda", "adjusted_ebitda", "-50", "-20", "better", "better"],
  [
    "cp-3c/refinancing-need/committed-resources",
    "committed_resources",
    "10",
    "20",
    "better",
    "better",
  ],
  [
    "cp-3c/refinancing-need/committed-resources",
    "committed_resources",
    "20",
    "10",
    "worse",
    "worse",
  ],
  ["cp-4/coverage-data/tightest-test-headroom", "covenant_headroom", "5", "10", "better", "better"],
  [
    "cp-4/coverage-data/tightest-test-headroom",
    "covenant_headroom",
    "-0.5",
    "-0.2",
    "better",
    "better",
  ],
  ["cp-2h/coverage-data/notches-to-next-trigger", "trigger_headroom", "2", "1", "worse", "worse"],
];

// Fields with no row: the page passes no key, so deltaTone is none, and Trend words the move without a direction.
const NO_ROW: readonly [string, string, string, string][] = [
  ["cp-1/coverage-data/ebitda-margin", "20", "22", "up"],
  ["cp-1/coverage-data/net-debt", "100", "90", "down"],
  ["cp-1/coverage-data/total-debt", "100", "110", "up"],
  ["cp-1/coverage-data/fcf", "10", "12", "up"],
  ["cp-1/coverage-data/cash", "637", "598", "down"],
  ["cp-1/coverage-data/secured-leverage", "2.0", "1.5", "down"],
  ["cp-2/coverage-data/interest-cover", "3", "4", "up"],
  ["cp-2a/coverage-data/interest-cover", "-1", "-2", "down"],
  ["cp-4/coverage-data/net-leverage", "4", "3", "down"],
];

/** The real deltaOf over a two-period fixture, FY2023 then FY2024 (the pattern of deltaTone.answerKey.test.ts). */
function delta(field: string, prior: string, current: string): Delta {
  const data = build(
    ["a"],
    [fact("a", field, prior, "x", "FY2023", null), fact("a", field, current, "x", "FY2024")],
  );
  const group = groupOf(data.periodGroups, null);
  const row = group ? rowsOf(data, group)[0] : undefined;
  if (!row) throw new Error("the fixture lacks its row");
  const found = deltaOf(row, data, field, field, "YoY");
  if (!found) throw new Error(`no delta for ${field} ${prior} to ${current}`);
  return found;
}

const word = (field: string, prior: string, current: string) =>
  changeTrend(field, { value: current, period: "FY2024" }, { value: prior, period: "FY2023" })
    ?.word;

describe("B: the badge and Coverage's Trend say the same thing", () => {
  it.each(B)(
    "%s (%s) %s to %s: tone %s, Trend %s",
    (field, key, prior, current, expected, trend) => {
      const change = exactDifference(current, prior);
      expect(tone(key, change, current, prior)).toBe(expected);
      expect(word(field, prior, current)).toBe(trend);
      expect(deltaTone(field, delta(field, prior, current))).toBe(expected);
    },
  );
  it.each(NO_ROW)("%s %s to %s: no tone, Trend %s", (field, prior, current, trend) => {
    expect(deltaTone(field, delta(field, prior, current))).toBe("none");
    expect(word(field, prior, current)).toBe(trend);
  });
});

// C. Sweep: 13 fields by 16 ordered endpoint pairs. The badge and Trend agree: both better, both worse, or the tone is
// flat or none and the word is no change, up or down.
const FIELDS: readonly [string, string][] = [
  ...new Map(B.map(([field, key]) => [field, key] as const)).entries(),
];
const ENDPOINTS = ["-1", "0", "0.5", "2"] as const;

describe("C: every ruled field and every endpoint pair, the badge and Trend agree", () => {
  it("has 13 fields and 16 pairs", () => {
    expect(FIELDS).toHaveLength(13);
    expect(ENDPOINTS.length ** 2).toBe(16);
  });
  it.each(FIELDS)("%s (%s)", (field, key) => {
    for (const prior of ENDPOINTS) {
      for (const current of ENDPOINTS) {
        const badge = tone(key, exactDifference(current, prior), current, prior);
        const trend = word(field, prior, current);
        const label = `${field} ${prior} to ${current}: ${badge} / ${String(trend)}`;
        if (badge === "better" || badge === "worse") expect(trend, label).toBe(badge);
        else expect(["no change", "up", "down"], label).toContain(trend);
      }
    }
  });
});

// D. The table, pinned as literals: [direction, endpointRule, keys, fields] for the 15 rows of section 1.9.2.
// Row 7 also holds reported_ebitda (C-D6-4).
const D: readonly {
  direction: "lower" | "higher";
  endpointRule: boolean;
  keys: string[];
  fields: string[];
}[] = [
  {
    direction: "lower",
    endpointRule: true,
    keys: ["leverage"],
    fields: ["cp-1/leverage/total-debt-ebitda", "cp-1/coverage-data/gross-leverage"],
  },
  {
    direction: "lower",
    endpointRule: true,
    keys: ["net_leverage"],
    fields: ["cp-1/leverage/net-debt-ebitda", "cp-1/coverage-data/net-leverage"],
  },
  {
    direction: "higher",
    endpointRule: true,
    keys: ["coverage", "interestCover"],
    fields: ["cp-1/interest-cover/ebitda-cash-interest", "cp-1/coverage-data/interest-cover"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["undrawn"],
    fields: [
      "cp-1/liquidity/undrawn-committed-facilities",
      "cp-1/coverage-data/undrawn-committed-facilities",
    ],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["committed_resources"],
    fields: ["cp-3c/refinancing-need/committed-resources"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["revenue"],
    fields: ["cp-1/revenue-and-ebitda/revenue", "cp-1/coverage-data/revenue"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["adjusted_ebitda", "reported_ebitda"],
    fields: ["cp-1/revenue-and-ebitda/adjusted-ebitda", "cp-1/coverage-data/ebitda-adjusted"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["covenant_headroom"],
    fields: ["cp-4/coverage-data/tightest-test-headroom"],
  },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["trigger_headroom"],
    fields: ["cp-2h/coverage-data/notches-to-next-trigger"],
  },
  { direction: "higher", endpointRule: false, keys: ["ebitda_margin"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["added_interest"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["gross_debt"], fields: [] },
  { direction: "lower", endpointRule: false, keys: ["netDebt", "net_debt"], fields: [] },
  { direction: "higher", endpointRule: false, keys: ["liquidity"], fields: [] },
  {
    direction: "higher",
    endpointRule: false,
    keys: ["freeCashFlow", "free_cash_flow"],
    fields: [],
  },
];

const canonical = (rows: readonly (typeof D)[number][]) =>
  rows
    .map((row) => ({ ...row, keys: [...row.keys].sort(), fields: [...row.fields].sort() }))
    .sort((a, b) => (a.keys[0] ?? "").localeCompare(b.keys[0] ?? ""));

describe("D: the one table holds the 15 rows of section 1.9.2", () => {
  it("equals the pinned literals, rows and cells in any order", () => {
    expect(D).toHaveLength(15);
    expect(canonical(DIRECTION_RULES)).toEqual(canonical(D));
  });
});

// E. movedColour(metric, change, current, prior).tone
const E: readonly [string, string, string | undefined, string | undefined, Tone][] = [
  ["net_leverage", "0.50", "0.50", "0.00", "worse"],
  ["leverage", "-0.50", "0.00", "0.50", "better"],
  ["leverage", "-0.50", "-1.20", "-0.70", "none"],
  ["leverage", "-0.50", undefined, undefined, "none"],
  ["coverage", "0.50", "2.50", "2.00", "better"],
  ["coverage", "0.50", "-0.20", "-0.70", "none"],
  ["coverage", "0.50", undefined, undefined, "none"],
  ["revenue", "20", undefined, undefined, "better"],
  ["cash", "5", "10", "5", "none"],
];

describe("E: movedColour takes the rule for the three multiples", () => {
  it.each(E)(
    "movedColour(%s, %s, %s, %s).tone is %s",
    (metric, change, current, prior, expected) => {
      expect(movedColour(metric, change, current, prior).tone).toBe(expected);
    },
  );
});

// D2. DIRECTION and TYPED_DIRECTION agree with DIRECTION_RULES (controller-owned).
// TYPED_DIRECTION is keyed by module then base name; its Coverage field id is `${module}/coverage-data/${slug(name)}`
// (the same relation `directionOf` in coverage/direction.ts uses), so both tables relate mechanically to a row.
const FIELD_DIRECTION = new Map(
  DIRECTION_RULES.flatMap((row) => row.fields.map((field) => [field, row.direction] as const)),
);
const TYPED_FIELDS = Object.entries(TYPED_DIRECTION).flatMap(([module, names]) =>
  Object.entries(names).map(
    ([name, direction]) => [`${module}/coverage-data/${slug(name)}`, direction] as const,
  ),
);

describe("D2: DIRECTION and TYPED_DIRECTION agree with DIRECTION_RULES", () => {
  it("every field of a row that is a key of DIRECTION has the row's direction", () => {
    for (const row of DIRECTION_RULES) {
      for (const field of row.fields) {
        if (Object.hasOwn(DIRECTION, field)) expect(DIRECTION[field], field).toBe(row.direction);
      }
    }
  });
  it("every key of DIRECTION is a field of some row with the same direction", () => {
    for (const [field, direction] of Object.entries(DIRECTION)) {
      expect(FIELD_DIRECTION.get(field), field).toBe(direction);
    }
  });
  it("every TYPED_DIRECTION entry is a field of some row with the same direction", () => {
    expect(TYPED_FIELDS.length).toBeGreaterThan(0);
    for (const [field, direction] of TYPED_FIELDS) {
      expect(FIELD_DIRECTION.get(field), field).toBe(direction);
    }
  });
  it("every coverage-data field of a row is a TYPED_DIRECTION entry with the row's direction", () => {
    const typed = new Map<string, string>(TYPED_FIELDS);
    for (const row of DIRECTION_RULES) {
      for (const field of row.fields) {
        if (field.includes("/coverage-data/")) expect(typed.get(field), field).toBe(row.direction);
      }
    }
  });
});
