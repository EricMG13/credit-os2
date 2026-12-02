// C-D5-2 answer key: deltaTone(field, delta) over every Coverage field whose direction signal.ts tone() knows.
// Expected tones are read from signal.ts, not from model.ts: tone() (signal.ts:146-166) knows a key only if it is in
// lowerIsBetter (signal.ts:76) or higherIsBetter (signal.ts:77-86); an unknown key or an unreadable change gives
// "none" (signal.ts:152); leverage keys (signal.ts:87) need both endpoints >= 1 and cover keys (signal.ts:88) >= 0
// (signal.ts:156-161, endpointSign signal.ts:90-93); a zero change is "flat" (signal.ts:162); otherwise a rise is
// better only for a higherIsBetter key (signal.ts:163).
import { describe, expect, it } from "vitest";
import { deltaOf, deltaTone, groupOf, rowsOf, type Delta } from "./model";
import { build, fact } from "./replyFixture";

// Typed CP-1 ids: TYPED_DIRECTION names (direction.ts:23-30) through the slug rule (direction.ts:36).
const GROSS = "cp-1/coverage-data/gross-leverage"; // direction.ts:25
const SECURED = "cp-1/coverage-data/secured-leverage"; // C-D5-1; no row in §1.9.2
const NET_TYPED = "cp-1/coverage-data/net-leverage"; // direction.ts:24
const COVER_TYPED = "cp-1/coverage-data/interest-cover"; // direction.ts:26
const UNDRAWN_TYPED = "cp-1/coverage-data/undrawn-committed-facilities"; // direction.ts:27
const REVENUE_TYPED = "cp-1/coverage-data/revenue"; // direction.ts:28
const EBITDA_TYPED = "cp-1/coverage-data/ebitda-adjusted"; // direction.ts:29
const HEADROOM = "cp-4/coverage-data/tightest-test-headroom"; // direction.ts:31
const NOTCHES = "cp-2h/coverage-data/notches-to-next-trigger"; // direction.ts:32
// Module field ids (direction.ts:7-13).
const TOTAL = "cp-1/leverage/total-debt-ebitda"; // direction.ts:7
const NET_MODULE = "cp-1/leverage/net-debt-ebitda"; // direction.ts:8
const COVER_MODULE = "cp-1/interest-cover/ebitda-cash-interest"; // direction.ts:9
const UNDRAWN = "cp-1/liquidity/undrawn-committed-facilities"; // direction.ts:10
const REVENUE = "cp-1/revenue-and-ebitda/revenue"; // direction.ts:11
const EBITDA = "cp-1/revenue-and-ebitda/adjusted-ebitda"; // direction.ts:12
const COMMITTED = "cp-3c/refinancing-need/committed-resources"; // direction.ts:13

/** The real deltaOf over a two-period fixture (as model.test.ts builds one); the figures are written, not computed. */
function delta(field: string, label: string, unit: string, prior: string, current: string): Delta {
  const data = build(
    ["a"],
    [fact("a", field, prior, unit, "FY2023", null), fact("a", field, current, unit, "FY2024")],
  );
  const group = groupOf(data.periodGroups, null);
  const row = group ? rowsOf(data, group)[0] : undefined;
  if (!row) throw new Error("the fixture lacks its row");
  const found = deltaOf(row, data, field, label, "YoY");
  if (!found) throw new Error(`no delta for ${field} ${prior} to ${current}`);
  return found;
}

describe("C-D5-2: a mapped field takes tone()'s tone for its key", () => {
  const cases: readonly [string, string, string, string, string, string, "better" | "worse"][] = [
    // id, label, unit, prior, current, key, expected
    [REVENUE, "revenue", "US$m", "100", "120", "revenue", "better"],
    [REVENUE, "revenue", "US$m", "120", "100", "revenue", "worse"],
    [REVENUE_TYPED, "revenue", "US$m", "100", "120", "revenue", "better"],
    [REVENUE_TYPED, "revenue", "US$m", "120", "100", "revenue", "worse"],
    [TOTAL, "total debt / EBITDA", "x", "3.00", "2.50", "leverage", "better"],
    [TOTAL, "total debt / EBITDA", "x", "2.50", "3.00", "leverage", "worse"],
    [GROSS, "gross leverage", "x", "2.80", "3.10", "leverage", "worse"],
    [GROSS, "gross leverage", "x", "3.10", "2.80", "leverage", "better"],
    [NET_MODULE, "net debt / EBITDA", "x", "3.00", "2.50", "net_leverage", "better"],
    [NET_MODULE, "net debt / EBITDA", "x", "2.50", "3.00", "net_leverage", "worse"],
    [NET_TYPED, "net leverage", "x", "3.00", "2.50", "net_leverage", "better"],
    [NET_TYPED, "net leverage", "x", "2.50", "3.00", "net_leverage", "worse"],
    [COVER_MODULE, "interest cover", "x", "2.00", "3.00", "interestCover", "better"],
    [COVER_MODULE, "interest cover", "x", "3.00", "2.00", "interestCover", "worse"],
    [COVER_TYPED, "interest cover", "x", "2.00", "3.00", "interestCover", "better"],
    [COVER_TYPED, "interest cover", "x", "3.00", "2.00", "interestCover", "worse"],
    [UNDRAWN, "undrawn", "US$m", "40", "50", "undrawn", "better"],
    [UNDRAWN, "undrawn", "US$m", "50", "40", "undrawn", "worse"],
    [UNDRAWN_TYPED, "undrawn committed facilities", "US$m", "50", "40", "undrawn", "worse"],
    [EBITDA, "adjusted EBITDA", "US$m", "180", "200", "adjusted_ebitda", "better"],
    [EBITDA, "adjusted EBITDA", "US$m", "200", "180", "adjusted_ebitda", "worse"],
    [EBITDA_TYPED, "EBITDA adjusted", "US$m", "200", "180", "adjusted_ebitda", "worse"],
    [EBITDA_TYPED, "EBITDA adjusted", "US$m", "180", "200", "adjusted_ebitda", "better"],
  ];
  it.each(cases)(
    "%s %s to %s gives the tone tone(%s) gives",
    (id, label, unit, prior, current, _key, expected) => {
      expect(deltaTone(id, delta(id, label, unit, prior, current))).toBe(expected);
    },
  );
});

describe("C-D5-2 kind 2 (pinned): net leverage with a non-positive endpoint is none", () => {
  // signal.ts:156-161: a leverage key needs both endpoints >= 1 in sign terms (positive).
  it("0 to 1 and 1 to 0 give none", () => {
    expect(deltaTone(NET_TYPED, delta(NET_TYPED, "net leverage", "x", "0", "1"))).toBe("none");
    expect(deltaTone(NET_TYPED, delta(NET_TYPED, "net leverage", "x", "1", "0"))).toBe("none");
  });
});

describe("C-D5-2 kind 3 (pinned): a negative interest cover is none", () => {
  // signal.ts:157-160: a cover key needs both endpoints >= 0.
  it("-0.50 to -1.00 gives none", () => {
    expect(
      deltaTone(COVER_TYPED, delta(COVER_TYPED, "interest cover", "x", "-0.50", "-1.00")),
    ).toBe("none");
  });
});

describe("C-D5-2: a field tone() does not know is none", () => {
  // No key for these in lowerIsBetter / higherIsBetter (signal.ts:76-86), so model.ts:744 (no TONE_KEY entry gives key "none") and signal.ts:162 (`if (!known || sign === null) return "none"`) give "none".
  it("CP-3C committed resources 10 to 20", () => {
    expect(deltaTone(COMMITTED, delta(COMMITTED, "committed resources", "US$m", "10", "20"))).toBe(
      "none",
    );
  });
  it("CP-4 tightest test headroom 5 to 10", () => {
    expect(deltaTone(HEADROOM, delta(HEADROOM, "tightest test headroom", "x", "5", "10"))).toBe(
      "none",
    );
  });
  it("CP-2H notches to next trigger 1 to 2", () => {
    expect(deltaTone(NOTCHES, delta(NOTCHES, "notches to next trigger", "notches", "1", "2"))).toBe(
      "none",
    );
  });
});

describe("C-D5-2 L1 (B1a review): a written + on the prior does not turn the badge grey", () => {
  // tone("net_leverage", "-0.75", "2.25", "+3.00"): the prior is positive, so signal.ts:163 gives "better" (lower is better).
  it("net leverage +3.00 to 2.25 gives better", () => {
    expect(deltaTone(NET_TYPED, delta(NET_TYPED, "net leverage", "x", "+3.00", "2.25"))).toBe(
      "better",
    );
  });
});

describe("S6-C1a PIN (C-D5-1): a secured-leverage delta is none", () => {
  // PIN, not a red key: it passes today. TONE_KEY has no secured-leverage entry and §1.9.2's table has no secured row,
  // so model.ts:744 (no TONE_KEY entry gives key "none") and signal.ts:162 (`if (!known || sign === null) return "none"`) give "none". No zero or negative endpoint.
  it("secured leverage 2.00 to 1.50 gives none", () => {
    expect(deltaTone(SECURED, delta(SECURED, "secured leverage", "x", "2.00", "1.50"))).toBe(
      "none",
    );
  });
});

describe("C-D5-2: no change is flat for a mapped field", () => {
  // signal.ts:162: a zero change with positive endpoints is "flat".
  it("net leverage 2.00 to 2.00 gives flat", () => {
    expect(deltaTone(NET_TYPED, delta(NET_TYPED, "net leverage", "x", "2.00", "2.00"))).toBe(
      "flat",
    );
  });
});
