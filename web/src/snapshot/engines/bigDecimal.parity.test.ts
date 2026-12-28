import { describe, expect, it } from "vitest";

import { makePayload } from "../components/payload.fixture";
import type { ModelRow } from "../types";
import {
  add,
  div38HalfEven,
  mul,
  parseBigDecimal,
  quantizeHalfEven,
  runwayPeriod,
  sub,
  toExactString,
  type BigDecimal,
} from "./bigDecimal";
import { DEFAULT_MODEL_ASSUMPTIONS, cellKey, evaluateModel } from "./modelEngine";

function decimal(text: string): BigDecimal {
  const value = parseBigDecimal(text);
  if (value === null) throw new Error(`Invalid test decimal: ${text}`);
  return value;
}

const fourPlaces = (value: BigDecimal) => toExactString(quantizeHalfEven(value, 4));

describe("CP-2G decimal parity", () => {
  it.each([
    ["1.2344500", "1.2344"],
    ["1.2344501", "1.2345"],
    ["1.2345500", "1.2346"],
    ["-1.2344500", "-1.2344"],
    ["-1.2345500", "-1.2346"],
    ["-0.00005", "0.0000"],
    ["123456789012345678901234567890123.12345", "123456789012345678901234567890123.1234"],
  ])("rounds %s straight to four places", (input, expected) => {
    expect(fourPlaces(decimal(input))).toBe(expected);
  });

  it.each([
    ["1", "3", "0.33333333333333333333333333333333333333"],
    ["-1", "6", "-0.16666666666666666666666666666666666667"],
    ["1.00", "2", "0.50"],
    [`1${"0".repeat(37)}5`, "1", `1${"0".repeat(38)}`],
    [`${"9".repeat(38)}5`, "1", `1${"0".repeat(39)}`],
  ])("divides %s by %s at 38 significant digits", (a, b, expected) => {
    expect(toExactString(div38HalfEven(decimal(a), decimal(b)))).toBe(expected);
  });

  it("retains exact sums and products beyond binary and ratio precision", () => {
    const large = decimal("100000000000000000000000000000000000000");
    const cent = decimal("0.01");
    const difference = sub(add(large, cent), large);
    expect(toExactString(mul(difference, decimal("2e-1")))).toBe("0.002");
    expect(() => div38HalfEven(large, decimal("0"))).toThrow(RangeError);
  });

  it("normalizes positive-exponent zero and rejects out-of-range decimal scales", () => {
    const zero = decimal("0e1000000000");
    expect(zero).toEqual({ coef: 0n, exp: 0 });
    expect(toExactString(zero)).toBe("0");
    expect(toExactString({ coef: 0n, exp: 1001 })).toBe("0");
    expect(toExactString(decimal("0.00"))).toBe("0.00");
    expect(() => parseBigDecimal("1e1000000000")).toThrow(RangeError);
    expect(() => add(decimal("1e1000"), decimal("1e-1"))).toThrow(RangeError);
    expect(() => quantizeHalfEven(decimal("1e-1000"), -1)).toThrow(RangeError);
  });

  it.each([4.125, 4.1250005])("rounds leverage %s half-up for display", (value) => {
    const { model, kpis } = makePayload();
    const row: ModelRow = {
      id: "leverage",
      label: "Net leverage",
      display: "Net leverage",
      style: "",
      groupParentId: null,
      editable: true,
      formatKind: "multiple",
      unit: null,
      cells: { ltm: { value: "4.6", display: "4.60x", traceId: null, reason: null } },
    };
    kpis.ltmNetLeverage.modelRef = {
      section: "Credit metrics",
      rowId: row.id,
      primaryPeriodId: "ltm",
      comparePeriodIds: [],
      formatKind: "multiple",
    };
    const key = cellKey(row.id, "ltm");
    const evaluated = evaluateModel(
      { ...model, sections: [{ id: "ratios", title: "Credit metrics", rows: [row] }] },
      kpis,
      DEFAULT_MODEL_ASSUMPTIONS,
      { [key]: value },
    );
    expect(evaluated.cells[key]).toMatchObject({ display: "4.13x", exactText: "4.125000" });
    expect(evaluated.liveKpis.ltmNetLeverage.display).toBe("4.13x");
  });
});

const facility = { available: decimal("50"), minimumCash: decimal("30") };
const schedule = [
  ["2027-03-31", "15"],
  ["2027-06-30", "10"],
  ["2027-09-30", "5"],
  ["2027-12-31", "80"],
] as const;

function runway(outflows: readonly (readonly [string, string])[]) {
  let opening = { cash: decimal("120"), drawn: decimal("0") };
  return schedule.map(([endDate, fcf], i) => {
    const period = runwayPeriod(opening, facility, {
      endDate,
      previousEndDate: schedule[i - 1]?.[0] ?? null,
      fcf: decimal(fcf),
      annualRate: decimal("0.06"),
      outflows: outflows.map(([date, amount]) => ({ date, amount: decimal(amount) })),
    });
    opening = period;
    return period;
  });
}

describe("AE-7 dated runway", () => {
  it("draws on maturity and accrues 15 days of interest before the quarter-end sweep", () => {
    const [, q2, q3] = runway([["2027-09-15", "150"]]);
    const maturity = q3?.events[0];
    if (q2 === undefined || q3 === undefined || maturity?.headroom == null) {
      throw new Error("Missing baseline maturity or quarter.");
    }
    expect(fourPlaces(q2.cash)).toBe("145.0000");
    expect(maturity.date).toBe("2027-09-15");
    expect(fourPlaces(maturity.cashBeforeDraw)).toBe("-5.0000");
    expect(fourPlaces(maturity.requiredDraw)).toBe("35.0000");
    expect(fourPlaces(maturity.headroom)).toBe("15.0000");
    expect(maturity.breachesMinimum).toBe(false);
    expect(fourPlaces(q3.interest)).toBe("0.0863");
    expect(fourPlaces(q3.drawn)).toBe("30.0863");
    expect(fourPlaces(q3.cash)).toBe("30.0000");
  });

  it("detects the shortfall on the maturity date after pre-maturity capex", () => {
    const [, , q3] = runway([
      ["2027-06-30", "10"],
      ["2027-09-01", "10"],
      ["2027-09-15", "150"],
      ["2027-12-01", "10"],
    ]);
    const maturity = q3?.events[0];
    if (maturity?.headroom == null) throw new Error("Missing stressed maturity.");
    expect(maturity.date).toBe("2027-09-15");
    expect(fourPlaces(maturity.requiredDraw)).toBe("55.0000");
    expect(fourPlaces(sub(decimal("0"), maturity.headroom))).toBe("5.0000");
    expect(maturity.breachesMinimum).toBe(true);
  });

  it("records a funding breach when quarter-end cash flow exhausts the revolver", () => {
    const { events } = runwayPeriod({ cash: decimal("35"), drawn: decimal("0") }, facility, {
      endDate: "2027-09-30",
      previousEndDate: "2027-06-30",
      fcf: decimal("-60"),
      annualRate: decimal("0.06"),
      outflows: [],
    });
    const [shortfall] = events;
    if (shortfall?.headroom == null) throw new Error("Missing quarter-end shortfall.");
    expect(shortfall.date).toBe("2027-09-30");
    expect(fourPlaces(shortfall.requiredDraw)).toBe("55.0000");
    expect(shortfall.breachesMinimum).toBe(true);
    expect(fourPlaces(shortfall.headroom)).toBe("-5.0000");
  });
});
