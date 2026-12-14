import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  computeCreditScore,
  computePortfolioProposal,
  computeValuationScore,
  lookupMatrix,
  RECOMMENDATION_TABLE,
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
    expect(() => computeCreditScore({ Scale: level })).toThrow(RangeError);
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

  it("orders names by plain case-sensitive code point", () => {
    const named = (name: string) => ({ name, valuation: 2, breached: false });
    const winner = (names: string[]) =>
      computePortfolioProposal(2, names.map(named)).winningInstrument;
    expect(winner(["alpha", "Beta"])).toBe("Beta");
    expect(winner(["Loan A", "Loan"])).toBe("Loan");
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
