import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  computeCreditScore,
  computePortfolioProposal,
  computeValuationScore,
  lookupMatrix,
  RECOMMENDATION_TABLE,
  RUBRIC_FACTORS,
  solveCapitalStructureValuation,
} from "./recommendationEngine";

interface Parity {
  credit_score_cases: {
    id: string;
    factors: Record<string, number | null>;
    expected: {
      score: number | null;
      score_name: string | null;
      scored: number;
      mean_text: string | null;
      floored: boolean;
    };
  }[];
  valuation_band_cases: {
    diff_bp: string | null;
    bucket_names: number;
    expected: number | null;
  }[];
  matrix_5x5: number[][];
  portfolio_proposal_cases: {
    id: string;
    credit_score: number | null;
    instruments: { name: string; valuation: number | null; breached: boolean }[];
    expected: {
      result: number | null;
      recommendation_name: string | null;
      held_to_mw: boolean;
      winning_instrument: string | null;
    };
  }[];
  ev_equity_solver_cases: {
    id: string;
    ltm_ebitda: number | null;
    net_debt: number | null;
    ev_multiple_input: number | null;
    equity_value_input: number | null;
    expected_ev: number | null;
    expected_equity: number | null;
    expected_multiple: number | null;
  }[];
}

const parity = JSON.parse(
  readFileSync(
    path.resolve(
      import.meta.dirname,
      "../../../../tests/fixtures/credit_snapshot/recommendation_parity.json",
    ),
    "utf8",
  ),
) as Parity;

function allFactors(level: number): Record<string, number | null> {
  return Object.fromEntries(RUBRIC_FACTORS.map((name) => [name, level]));
}

describe("computeCreditScore", () => {
  it.each(parity.credit_score_cases)("$id", ({ factors, expected }) => {
    expect(computeCreditScore(factors)).toEqual({
      score: expected.score,
      scoreName: expected.score_name,
      scored: expected.scored,
      meanText: expected.mean_text,
      floored: expected.floored,
    });
  });

  it.each([0, 6, 2.5, Number.NaN])("refuses a level of %s", (level) => {
    expect(() => computeCreditScore({ ...allFactors(3), Scale: level })).toThrow(RangeError);
  });

  it("names the factors of the parity fixture's scorecards", () => {
    const fixture = Object.keys(parity.credit_score_cases[0]?.factors ?? {});
    expect([...RUBRIC_FACTORS].sort()).toEqual(fixture.sort());
  });

  it.each(["Maturity Profile", "liquidity"])("refuses the misspelled factor %s", (wrong) => {
    const right = wrong === "liquidity" ? "Liquidity" : "Maturity profile";
    const factors = Object.fromEntries(
      Object.entries(allFactors(2)).map(([name, level]) =>
        name === right ? [wrong, 5] : [name, level],
      ),
    );
    expect(() => computeCreditScore(factors)).toThrow(RangeError);
  });

  it("refuses an extra factor", () => {
    expect(() => computeCreditScore({ ...allFactors(2), Management: 5 })).toThrow(RangeError);
  });

  it("refuses a partial scorecard", () => {
    const partial = Object.fromEntries(Object.entries(allFactors(2)).slice(0, 12));
    expect(() => computeCreditScore(partial)).toThrow(RangeError);
  });
});

describe("computeValuationScore", () => {
  it.each(parity.valuation_band_cases)(
    "$diff_bp bp over $bucket_names names",
    ({ diff_bp, bucket_names, expected }) => {
      expect(computeValuationScore(diff_bp, bucket_names)).toBe(expected);
    },
  );

  // Python quantizes the difference to six places, half away from zero, before banding.
  it.each([
    ["40.000001", 2],
    ["40.0000004", 3],
    ["40.0000005", 2],
    ["-40.0000005", 4],
    ["99.9999995", 1],
    ["+100.0", 1],
    ["-0", 3],
  ])("bands %s as %i", (diff, expected) => {
    expect(computeValuationScore(diff, 5)).toBe(expected);
  });

  it("reads a number the same way as its text", () => {
    expect(computeValuationScore(100, 5)).toBe(1);
    expect(computeValuationScore(-40.01, 5)).toBe(4);
    expect(computeValuationScore(1e-7, 5)).toBe(3);
  });

  it.each(["", "n/a", "1e3", "12bp", Number.NaN, Number.POSITIVE_INFINITY])(
    "refuses %s rather than banding it",
    (diff) => {
      expect(() => computeValuationScore(diff, 5)).toThrow(RangeError);
    },
  );
});

describe("computeValuationScore edge cases", () => {
  it.each([Number.NaN, Number.POSITIVE_INFINITY, -1, 4.5, 5.5])(
    "refuses a bucket of %s names",
    (names) => {
      expect(() => computeValuationScore("0", names)).toThrow(RangeError);
      expect(() => computeValuationScore(null, names)).toThrow(RangeError);
    },
  );

  it("refuses an invalid difference even over a thin bucket", () => {
    expect(() => computeValuationScore("n/a", 4)).toThrow(RangeError);
    expect(() => computeValuationScore(Number.NaN, 4)).toThrow(RangeError);
  });

  it("bands numbers too large to print without an exponent", () => {
    expect(computeValuationScore(1e21, 5)).toBe(1);
    expect(computeValuationScore(-1e21, 5)).toBe(5);
  });

  it.each([".5", "-.5", "+.5"])("reads %s as a decimal", (diff) => {
    expect(computeValuationScore(diff, 5)).toBe(3);
  });
});

describe("lookupMatrix", () => {
  it("holds the methodology table and reads all 25 cells", () => {
    expect(RECOMMENDATION_TABLE).toEqual(parity.matrix_5x5);
    parity.matrix_5x5.forEach((row, credit) => {
      row.forEach((cell, valuation) => {
        expect(lookupMatrix(credit + 1, valuation + 1)).toBe(cell);
      });
    });
  });

  it("is blank without either score and refuses one outside 1 to 5", () => {
    expect(lookupMatrix(null, 1)).toBeNull();
    expect(lookupMatrix(1, null)).toBeNull();
    expect(() => lookupMatrix(0, 1)).toThrow(RangeError);
    expect(() => lookupMatrix(null, 6)).toThrow(RangeError);
  });
});

describe("computePortfolioProposal", () => {
  it.each(parity.portfolio_proposal_cases)("$id", ({ credit_score, instruments, expected }) => {
    const proposed = computePortfolioProposal(credit_score, instruments);
    expect(proposed).toEqual({
      result: expected.result,
      recommendationName: expected.recommendation_name,
      heldToMw: expected.held_to_mw,
      winningInstrument: expected.winning_instrument,
    });
    expect(computePortfolioProposal(credit_score, [...instruments].reverse())).toEqual(proposed);
  });

  it("names no instrument when none has a Valuation", () => {
    expect(
      computePortfolioProposal(2, [{ name: "Loan", valuation: null, breached: true }]),
    ).toEqual({ result: null, recommendationName: null, heldToMw: false, winningInstrument: null });
  });

  it("refuses a Credit Score outside 1 to 5 even with no instruments", () => {
    expect(() => computePortfolioProposal(99, [])).toThrow(RangeError);
  });

  it("orders names by plain case-sensitive code point", () => {
    const named = (name: string) => ({ name, valuation: 2, breached: false });
    const winner = (names: string[]) =>
      computePortfolioProposal(2, names.map(named)).winningInstrument;
    expect(winner(["alpha", "Beta"])).toBe("Beta");
    expect(winner(["Loan A", "Loan"])).toBe("Loan");
  });

  it("C-L3: breaks ties deterministically matching Python _tie_key regardless of input order", () => {
    const base = { name: "Term Loan", valuation: 2, breached: false };
    const candidates = [
      { ...base, assetType: "loan", ratingBucket: "B", levelBp: "400.0", price: "99", key: "k2" },
      { ...base, assetType: "loan", ratingBucket: "B", levelBp: "400", price: "99", key: "k1" },
      { ...base, assetType: "bond", ratingBucket: "B", levelBp: "450", price: "98", key: "k3" },
      { ...base, assetType: "loan", ratingBucket: "B", levelBp: null, price: "100", key: "k4" },
    ];
    // bond < loan on assetType
    expect(computePortfolioProposal(2, candidates).winningInstrument).toBe("Term Loan");
    // rankingName decides tie before displayed name:
    const ranked = [
      { ...base, name: "Displayed B", rankingName: "Z-rank", assetType: "loan", key: "b" },
      { ...base, name: "Displayed A", rankingName: "A-rank", assetType: "loan", key: "a" },
    ];
    expect(computePortfolioProposal(2, ranked).winningInstrument).toBe("Displayed A");
    expect(computePortfolioProposal(2, [...ranked].reverse()).winningInstrument).toBe(
      "Displayed A",
    );

    const byTieFields = [
      {
        ...base,
        name: "T-bond",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: 400,
        price: "99.0",
        key: "k2",
      },
      {
        ...base,
        name: "T-null-bp",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: null,
        price: "99.0",
        key: "k1",
      },
    ];
    expect(computePortfolioProposal(2, byTieFields).winningInstrument).toBe("T-null-bp");
    expect(computePortfolioProposal(2, [...byTieFields].reverse()).winningInstrument).toBe(
      "T-null-bp",
    );

    const byPriceAndKey = [
      {
        ...base,
        name: "HigherKey",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: "400.0",
        price: "99",
        key: "k2",
      },
      {
        ...base,
        name: "LowerWrittenBp",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: "400",
        price: "99",
        key: "k2",
      },
    ];
    expect(computePortfolioProposal(2, byPriceAndKey).winningInstrument).toBe("LowerWrittenBp");
    expect(computePortfolioProposal(2, [...byPriceAndKey].reverse()).winningInstrument).toBe(
      "LowerWrittenBp",
    );

    const byKey = [
      {
        ...base,
        name: "Second",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: "400",
        price: "99",
        key: "b",
      },
      {
        ...base,
        name: "First",
        rankingName: "Same",
        assetType: "loan",
        ratingBucket: "B",
        levelBp: "400",
        price: "99",
        key: "a",
      },
    ];
    expect(computePortfolioProposal(2, byKey).winningInstrument).toBe("First");
    expect(computePortfolioProposal(2, [...byKey].reverse()).winningInstrument).toBe("First");
  });
});

describe("solveCapitalStructureValuation", () => {
  it.each(parity.ev_equity_solver_cases)("$id", (entry) => {
    expect(
      solveCapitalStructureValuation({
        ltmEbitda: entry.ltm_ebitda,
        netDebt: entry.net_debt,
        evMultipleInput: entry.ev_multiple_input,
        equityValueInput: entry.equity_value_input,
      }),
    ).toEqual({
      ev: entry.expected_ev,
      equity: entry.expected_equity,
      multiple: entry.expected_multiple,
    });
  });

  it("leaves missing figures missing, never zero", () => {
    const blank = { ev: null, equity: null, multiple: null };
    const none = { ltmEbitda: null, netDebt: null, evMultipleInput: null, equityValueInput: null };
    expect(solveCapitalStructureValuation(none)).toEqual(blank);
    expect(solveCapitalStructureValuation({ ...none, evMultipleInput: 8 })).toEqual(blank);
    expect(solveCapitalStructureValuation({ ...none, ltmEbitda: 100, evMultipleInput: 8 })).toEqual(
      { ev: 800, equity: null, multiple: 8 },
    );
    expect(
      solveCapitalStructureValuation({ ...none, ltmEbitda: 100, equityValueInput: 500 }),
    ).toEqual({ ev: null, equity: 500, multiple: null });
  });
});

describe("solveCapitalStructureValuation guards", () => {
  const none = { ltmEbitda: null, netDebt: null, evMultipleInput: null, equityValueInput: null };
  const keys = ["ltmEbitda", "netDebt", "evMultipleInput", "equityValueInput"] as const;

  it.each(
    keys.flatMap((key) =>
      [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY].map(
        (value) => [key, value] as const,
      ),
    ),
  )("refuses %s of %s", (key, value) => {
    expect(() => solveCapitalStructureValuation({ ...none, [key]: value })).toThrow(RangeError);
  });

  it.each([
    ["EV from a multiple", { ltmEbitda: 1e308, evMultipleInput: 10 }],
    ["equity", { ltmEbitda: 1e307, evMultipleInput: 10, netDebt: -1e308 }],
    ["EV from equity", { equityValueInput: 1e308, netDebt: 1e308 }],
    ["the multiple", { ltmEbitda: 1e-300, equityValueInput: 1e308, netDebt: 0 }],
  ])("refuses an overflow in %s", (_, inputs) => {
    expect(() => solveCapitalStructureValuation({ ...none, ...inputs })).toThrow(RangeError);
  });
});
