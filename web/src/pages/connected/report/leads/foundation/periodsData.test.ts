// Retained from the deleted Periods tile tests: the pure period-strip and caption behaviour that
// still ships. The first cases read retained TransDigm CP-1 handoffs (outdated evidence: shape and
// scope only); the rest are mutations (`fixtures/mutations.ts`) or synthetic entries built from the
// module contract (the CP-1 `Chart data: revenue and EBITDA` table); not a real handoff.
import { describe, expect, it } from "vitest";
import { entry, section, table } from "../../overview/rows.fixture";
import { cp1Entry, distressedCp1Entry, relativeValueCp1Entry } from "../fixtures/load";
import {
  ltmCp1,
  mixedPeriodsCp1,
  OUTSIDE,
  setCell,
  setLabelled,
  threePeriodCp1,
} from "../fixtures/mutations";
import { periodStrip, periodsCaption } from "./periodsData";

/** The three-period mutation with FY2022's two stated figures (2646) made gaps too. */
const allGapFy2022 = () => {
  let data = setCell(
    threePeriodCp1(),
    "Chart data: revenue and EBITDA",
    2,
    "Adjusted EBITDA",
    OUTSIDE,
  );
  data = setLabelled(data, "T4.4 Income statement", "EBITDA (Reported)", "FY2022", OUTSIDE);
  return data;
};

describe("periodStrip", () => {
  const revenue = (labels: string[]) =>
    entry(
      "CP-1",
      [],
      [
        section(
          "Chart data: revenue and EBITDA",
          30,
          table(
            32,
            ["Period", "Revenue", "Adjusted EBITDA", "Reporting unit", "Basis and limitation"],
            labels.map((label) => [label, "100", "40", "US$m", "Annual."]),
          ),
        ),
      ],
    );
  it("keeps a true year axis: a year between two stated years is drawn as not stated", () => {
    const strip = periodStrip(revenue(["FY2021", "FY2024"]));
    expect(strip.axis.map((p) => [p.label, p.state.kind])).toEqual([
      ["FY2021", "figures"],
      ["FY2022", "unstated"],
      ["FY2023", "unstated"],
      ["FY2024", "figures"],
    ]);
    // Three years apart: no comparison is named (a change is only between years one apart).
    expect(strip.comparison).toBeNull();
  });
  it("puts non-annual periods on the axis when no period is annual", () => {
    const strip = periodStrip(revenue(["H1 2024", "H2 2024"]));
    expect(strip.axis.map((p) => p.label)).toEqual(["H1 2024", "H2 2024"]);
    expect(strip.apart).toEqual([]);
  });
});

describe("periodsCaption: the line drawn for plain periods", () => {
  it("names the stated periods of the accepted handoff and of the one-period draft", () => {
    expect(periodsCaption(cp1Entry())).toBe("Each figure in its stated period: FY2023, FY2024");
    expect(periodsCaption(relativeValueCp1Entry())).toBe(
      "Each figure in its stated period: FY2024",
    );
    expect(periodsCaption(distressedCp1Entry())).toBe(
      "Each figure in its stated period: FY2023, FY2024",
    );
  });
  it("is null where the full strip is needed: three periods, another kind, or a gap period", () => {
    expect(periodsCaption(threePeriodCp1())).toBeNull();
    expect(periodsCaption(ltmCp1())).toBeNull();
    expect(periodsCaption(allGapFy2022())).toBeNull();
  });
  it("says nothing without a period", () => {
    expect(periodsCaption(entry("CP-1", [], []))).toBeNull();
  });
});

// The ruling of 2026-11-25: the stated periods in the one period order. The fixture writes its
// rows scrambled; the expected order is written by hand.
describe("periodStrip: five scrambled periods", () => {
  it("lists fiscal years on the axis, then LTM, PF and the forecast year, in that order", () => {
    const strip = periodStrip(mixedPeriodsCp1());
    expect(strip.axis.map((one) => one.label)).toEqual(["FY2023", "FY2024"]);
    expect(strip.apart.map((one) => one.label)).toEqual(["LTM Jun-2025", "PF FY2024", "FY2025E"]);
    expect(strip.shown).toEqual(["FY2023", "FY2024", "LTM Jun-2025", "PF FY2024", "FY2025E"]);
    expect([strip.ordered, strip.unplaced]).toEqual([true, []]);
  });
});
