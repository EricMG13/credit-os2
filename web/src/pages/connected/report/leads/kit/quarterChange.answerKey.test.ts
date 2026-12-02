// S2 answer key OI-1. Expected values are written by hand from the inputs built here; none is
// computed by the code under test. Controller's file: the implementer does not edit it.
import { describe, expect, it } from "vitest";
import { changeBetween, changePeriodLabel } from "./changes";
import { comparisonOf, periodOf } from "./tables";

const p = (label: string) => {
  const period = periodOf(label);
  if (!period) throw new Error(label);
  return period;
};
const side = (period: string, cell: string, unit = "$m") => ({ period, cell, unit });

describe("OI-1 comparisonOf on quarters", () => {
  it("pairs consecutive quarters", () => {
    expect(comparisonOf([p("Q2 2024"), p("Q3 2024")])).toEqual({ from: "Q2 2024", to: "Q3 2024" });
  });
  it("pairs consecutive quarters across a year end", () => {
    expect(comparisonOf([p("Q4 2024"), p("Q1 2025")])).toEqual({ from: "Q4 2024", to: "Q1 2025" });
  });
  it("draws no pair for quarters that are not consecutive", () => {
    expect(comparisonOf([p("Q1 2024"), p("Q3 2024")])).toBeNull();
  });
  it("draws no pair across a quarter and a fiscal year", () => {
    expect(comparisonOf([p("Q4 2024"), p("FY2025")])).toBeNull();
  });
  it("keeps the annual pair when annual periods exist", () => {
    expect(comparisonOf([p("FY2023"), p("FY2024"), p("Q2 2024"), p("Q3 2024")])).toEqual({
      from: "FY2023",
      to: "FY2024",
    });
  });
});

describe("OI-1 changeBetween on quarters", () => {
  it("is the exact difference of consecutive quarters", () => {
    const change = changeBetween(side("Q2 2024", "100"), side("Q3 2024", "112"));
    expect(change).toMatchObject({ text: "12", stated: false, sign: 1 });
  });
  it("is null for quarters two apart", () => {
    expect(changeBetween(side("Q1 2024", "100"), side("Q3 2024", "112"))).toBeNull();
  });
  it("is null across a quarter and a fiscal year", () => {
    expect(changeBetween(side("Q4 2024", "100"), side("FY2025", "112"))).toBeNull();
  });
  it("is null between different units", () => {
    expect(
      changeBetween(side("Q2 2024", "100", "$m"), side("Q3 2024", "112", "USD millions")),
    ).toBeNull();
  });
});

describe("OI-1 changePeriodLabel", () => {
  it("names consecutive quarters QoQ", () => {
    expect(changePeriodLabel("Q2 2024", "Q3 2024")).toBe("QoQ");
  });
});
