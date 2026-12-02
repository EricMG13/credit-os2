import { describe, expect, it } from "vitest";
import type { Fact } from "../coverageData";
import { TYPED_DIRECTION, headroom, changeTrend, verdict } from "./direction";
import cases from "./coverageMath.cases.json";
import type { Trend } from "./direction";

const NET = "cp-1/leverage/net-debt-ebitda";
const UNDRAWN = "cp-1/liquidity/undrawn-committed-facilities";

function row(text: string, more: Partial<Fact> = {}): Fact {
  return {
    field: "f",
    issuer: "i",
    run: "r",
    period: null,
    row: "Net leverage",
    text,
    at: Number(text) || 0,
    unit: "x",
    line: 7,
    output: "o",
    sha256: "s",
    ...more,
  };
}

describe("verdict", () => {
  it("reads lower and higher fields by the sign of the change", () => {
    expect(verdict(NET, "4.4", "-0.4")).toBe("better");
    expect(verdict(NET, "4.4", "0.4")).toBe("worse");
    expect(verdict(UNDRAWN, "511", "-39")).toBe("worse");
    expect(verdict(UNDRAWN, "511", "39")).toBe("better");
  });
  it("is none for no change, and null for a negative multiple, an unlisted field or cash", () => {
    expect(verdict(NET, "4.4", "0")).toBe("none");
    expect(verdict(NET, "-1.2", "-0.4")).toBeNull();
    expect(verdict(NET, "4.0", "9")).toBeNull();
    expect(verdict("cp-9/other/thing", "1", "1")).toBeNull();
    expect(verdict("cp-1/liquidity/cash", "637", "-39")).toBeNull();
  });
});

describe("headroom", () => {
  it("is threshold minus current for the below words", () => {
    expect(headroom(row("4.5", { direction: "Passes at or below" }), row("3.2"))).toBe("1.3");
    expect(headroom(row("4.5", { direction: "Passes below" }), row("5.0"))).toBe("-0.5");
  });
  it("is current minus threshold for the above words", () => {
    expect(headroom(row("2.0", { direction: "Passes at or above" }), row("2.4"))).toBe("0.4");
    expect(headroom(row("2.0", { direction: "Passes above" }), row("1.5"))).toBe("-0.5");
  });
  it("is null for other units, a non-figure, no or unruled direction, or unpaired rows", () => {
    const t = row("4.5", { direction: "Passes below" });
    expect(headroom(t, row("3.2", { unit: "USD millions" }))).toBeNull();
    expect(headroom(t, row("n/a", { at: null }))).toBeNull();
    expect(
      headroom(
        row("4.5", { at: null, text: "Not supplied", direction: "Passes below" }),
        row("3.2"),
      ),
    ).toBeNull();
    expect(headroom(row("4.5"), row("3.2"))).toBeNull();
    expect(headroom(row("4.5", { direction: "Within" }), row("3.2"))).toBeNull();
    expect(headroom(t, row("3.2", { direction: "Passes above" }))).toBeNull();
    expect(headroom(t, row("3.2", { line: 8 }))).toBeNull();
    expect(headroom(t, row("3.2", { run: "other" }))).toBeNull();
    expect(headroom(t, row("3.2", { output: "p" }))).toBeNull();
  });
});

describe("typed field directions (R15-13)", () => {
  it("lists exactly the ruled fields, by module (R15-29)", () => {
    expect(TYPED_DIRECTION).toEqual({
      "cp-1": {
        "net leverage": "lower",
        "gross leverage": "lower",
        "interest cover": "higher",
        "undrawn committed facilities": "higher",
        revenue: "higher",
        "EBITDA adjusted": "higher",
      },
      "cp-4": { "tightest test headroom": "higher" },
      "cp-2h": { "notches to next trigger": "higher" },
    });
  });
  it("gives CP-2 levels and CP-2A stressed figures no direction (R15-29)", () => {
    expect(verdict("cp-2/coverage-data/interest-cover", "4", "1")).toBeNull();
    expect(verdict("cp-2/coverage-data/net-leverage", "4", "-1")).toBeNull();
    expect(verdict("cp-2a/coverage-data/interest-cover", "4", "1")).toBeNull();
    expect(verdict("cp-1/coverage-data/interest-cover", "4", "1")).toBe("better");
    expect(verdict("cp-4/coverage-data/tightest-test-headroom", "4", "1")).toBe("better");
    expect(verdict("cp-4/coverage-data/net-leverage", "4", "1")).toBeNull();
    expect(verdict("cp-2h/coverage-data/notches-to-next-trigger", "4", "1")).toBe("better");
    expect(verdict("cp-1/coverage-data/tightest-test-headroom", "4", "1")).toBeNull();
    expect(
      changeTrend(
        "cp-2/coverage-data/interest-cover",
        { value: "4", period: "2025-04-30" },
        { value: "3", period: "2024-04-30" },
      )?.word,
    ).toBe("up");
  });
  it("judges a typed field and leaves cash and others without a direction", () => {
    expect(verdict("net leverage", "4.0", "-0.4")).toBe("better");
    expect(verdict("gross leverage", "-1", "-0.4")).toBeNull();
    expect(verdict("revenue", "90", "-10")).toBe("worse");
    expect(verdict("cash", "600", "-37")).toBeNull();
    expect(verdict("capex", "600", "-37")).toBeNull();
  });
});

type TrendCase = {
  name: string;
  field: string;
  current: { value: string; period: string };
  earlier: { value: string; period: string };
  expect: Trend | null;
};

describe("trend", () => {
  it.each(cases.trend as TrendCase[])("$name", ({ field, current, earlier, expect: want }) => {
    expect(changeTrend(field, current, earlier)).toEqual(want);
  });
  it("uses none of the valuation words", () => {
    for (const c of cases.trend as TrendCase[]) {
      expect(JSON.stringify(changeTrend(c.field, c.current, c.earlier))).not.toMatch(
        /improv|deteriorat|score|weight/i,
      );
    }
  });
});

describe("trend reads the written period labels (R15-15)", () => {
  const at = (value: string, period: string) => ({ value, period });
  it("FY2023 to FY2024 is a year apart, however the fiscal ends fall", () => {
    expect(changeTrend("net leverage", at("3.0", "FY2024"), at("3.5", "FY2023"))).toEqual({
      apart: "year",
      change: "-0.5",
      word: "better",
    });
  });
  it("FY2024 against LTM Sep-24 and LTM Jun-24 to LTM Sep-24 give no trend", () => {
    expect(changeTrend("revenue", at("110", "LTM Sep-24"), at("100", "FY2024"))).toBeNull();
    expect(changeTrend("revenue", at("110", "LTM Sep-24"), at("100", "LTM Jun-24"))).toBeNull();
  });
  it("a field named after Object.prototype has no direction", () => {
    expect(verdict("constructor", "4", "1")).toBeNull();
    expect(verdict("toString", "4", "1")).toBeNull();
    expect(changeTrend("constructor", at("5", "FY2024"), at("4", "FY2023"))?.word).toBe("up");
  });
  it("a typed field named by its reply id maps back to its base name exactly", () => {
    expect(
      changeTrend("cp-1/coverage-data/net-leverage", at("3.0", "FY2024"), at("3.5", "FY2023"))
        ?.word,
    ).toBe("better");
    expect(verdict("cp-1/coverage-data/interest-cover", "4", "1")).toBe("better");
    expect(verdict("cp-1/coverage-data/net-leverages", "4", "1")).toBeNull();
    expect(verdict("cp-1/other-group/net-leverage", "4", "1")).toBeNull();
  });
});
