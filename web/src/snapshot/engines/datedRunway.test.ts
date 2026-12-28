import { describe, expect, it } from "vitest";
import {
  evaluateDatedLiquidity,
  quantizeFourPlaces,
  type DatedLiquidityInput,
} from "./datedRunway";

// FX-10 in the approved Revision 5 spec. The expected values below are literal.
const baseline: DatedLiquidityInput = {
  currency: "USD",
  unit: "millions",
  openingCash: "120",
  revolverAvailable: "50",
  revolverRate: "0.06",
  minimumCash: "30",
  quarterlyFcf: [
    { date: "2027-03-31", amount: "15" },
    { date: "2027-06-30", amount: "10" },
    { date: "2027-09-30", amount: "5" },
  ],
  maturities: [{ date: "2027-09-15", label: "Maturity", amount: "150" }],
  datedCapex: [],
  undatedReceipts: [],
};
const stressed: DatedLiquidityInput = {
  ...baseline,
  datedCapex: [
    { date: "2027-06-30", amount: "10", unit: "USD millions" },
    { date: "2027-09-01", amount: "10", unit: "USD millions" },
  ],
};
const june = (result: ReturnType<typeof evaluateDatedLiquidity>) =>
  result.periods.find(({ periodEndDate }) => periodEndDate === "2027-06-30")?.endingCash;

describe("FX-10. Dated liquidity at four decimal places", () => {
  it("EX-K4-01..02 K4-B keeps the maturity date and distinguishes headroom from required draw", () => {
    const result = evaluateDatedLiquidity(baseline);
    expect(june(result)).toBe("145.0000");
    expect(result.datedMinimum).toEqual({
      eventDate: "2027-09-15",
      cashBeforeDraw: "-5.0000",
      drawAmount: "35.0000",
      projectedAvailableLiquidity: "15.0000",
      shortfallAmount: null,
      breachesMinimum: false,
    });
    expect(result.firstBreachDate).toBeNull();
    expect(result.shortfallAmount).toBeNull();
  });

  it("EX-K4-03..04 and EX-K4-25 K4-S matches every PV-1 field, including the uncapped draw", () => {
    const result = evaluateDatedLiquidity(stressed);
    expect(june(result)).toBe("135.0000");
    expect(result.datedMinimum).toEqual({
      eventDate: "2027-09-15",
      cashBeforeDraw: "-25.0000",
      drawAmount: "55.0000",
      projectedAvailableLiquidity: "-5.0000",
      shortfallAmount: "5.0000",
      breachesMinimum: true,
    });
    expect(result.firstBreachDate).toBe("2027-09-15");
    expect(result.shortfallAmount).toBe("5.0000");
  });

  it("EX-K4-05 K4-R keeps the shortfall even when quarter-end cash recovers", () => {
    const result = evaluateDatedLiquidity({
      ...stressed,
      quarterlyFcf: [...baseline.quarterlyFcf.slice(0, 2), { date: "2027-09-30", amount: "80" }],
    });
    expect(result.firstBreachDate).toBe("2027-09-15");
    expect(result.shortfallAmount).toBe("5.0000");
    expect(result.periods.at(-1)).toEqual({ periodEndDate: "2027-09-30", endingCash: "54.8644" });
  });

  it("EX-K4-06 K4-NT leaves a missing maturity day unplaced", () => {
    const result = evaluateDatedLiquidity({
      ...stressed,
      maturities: [{ date: null, label: "Q3 2027", amount: "150" }],
    });
    expect(result.timingStatus).toBe("missing_timing");
    expect(result.disclosures).toContain("Timing is missing for a capex outflow or maturity.");
    expect(result.firstBreachDate).toBeNull();
    expect(result.shortfallAmount).toBeNull();
    expect(result.events).toEqual([]);
    expect(result.periods).toEqual([]);
  });

  it("EX-K4-07 K4-NI records an undated receipt outside the cash path", () => {
    const result = evaluateDatedLiquidity({
      ...stressed,
      undatedReceipts: [{ label: "Receipt", amount: "80" }],
    });
    expect(result.firstBreachDate).toBe("2027-09-15");
    expect(result.shortfallAmount).toBe("5.0000");
    expect(result.undatedReceipts).toEqual([
      { label: "Receipt", amount: "80.0000", date: null, dated: false },
    ]);
  });

  it("EX-K4-08 K4-NR keeps the funding requirement when availability is missing", () => {
    const result = evaluateDatedLiquidity({ ...stressed, revolverAvailable: null });
    expect(result.revolverAvailabilityStatus).toBe("missing");
    expect(result.disclosures).toContain("Revolver availability is missing.");
    expect(result.datedMinimum).toMatchObject({
      eventDate: "2027-09-15",
      drawAmount: "55.0000",
      projectedAvailableLiquidity: null,
      breachesMinimum: null,
    });
    expect(result.firstBreachDate).toBeNull();
    expect(result.shortfallAmount).toBeNull();
  });

  it("EX-K4-26 RD-1 performs a single half-even rounding to the output scale", () => {
    expect(quantizeFourPlaces("1.2344501")).toBe("1.2345");
    expect(quantizeFourPlaces("1.2344500")).toBe("1.2344");
    expect(quantizeFourPlaces("-1.2344501")).toBe("-1.2345");
    expect(quantizeFourPlaces("0")).toBe("0.0000");
  });
});
