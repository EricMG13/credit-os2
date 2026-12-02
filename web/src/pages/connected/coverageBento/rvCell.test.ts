// Re-keyed at S6-C5b (S6-Q6; phase-c-plan.md 3.6, 3.3): a cell is a value token. `isNotSupplied(value)`
// is `"missing" in value`; the string rule (a lone dash, a text starting with "#") is deleted with its
// tests, because S4 decides what is missing and the page never re-derives it (K6 :442-448). The
// implementer does not edit this file. Expected strings are worked by hand through
// displayNumber(text, unit, "table") (web/src/utils/displayNumber.ts:36-54).
import { isNotSupplied, rvCellText } from "./rvCell";
import type { RvValue } from "../coverage/rvReply";

const number = (text: string): RvValue => ({ text, kind: "number" });

describe("rvCell on value tokens", () => {
  it.each<[string, RvValue]>([
    ["an error token", { missing: true, token: "#N/A N/A" }],
    ["a dash token", { missing: true, token: "-" }],
    ["a blank cell", { missing: true }],
  ])("%s is not supplied and draws a dash", (_label, value) => {
    expect(isNotSupplied(value)).toBe(true);
    expect(rvCellText(value)).toBe("–");
    expect(rvCellText(value, "bps")).toBe("–");
  });

  it("a supplied zero is a number, not missing", () => {
    expect(isNotSupplied(number("0"))).toBe(false);
    expect(rvCellText(number("0"))).toBe("0");
  });

  it("text that looks like a gap is supplied when S4 says it is: the page does not re-derive 'missing'", () => {
    // Under the old string rule each of these was a dash; as tokens they are what S4 sent.
    for (const text of ["-", "–", "#N/A N/A", "#REF!", ""]) {
      const value: RvValue = { text, kind: "text" };
      expect(isNotSupplied(value)).toBe(false);
    }
    expect(rvCellText({ text: "#N/A N/A", kind: "text" })).toBe("#N/A N/A");
  });

  it("draws number tokens through the table notation, with the unit given", () => {
    expect(rvCellText(number("342.7"))).toBe("342.7");
    expect(rvCellText(number("-0.0625"))).toBe("(0.0625)");
    expect(rvCellText(number("1309.2"))).toBe("1,309.2");
    expect(rvCellText(number("97.10"))).toBe("97.10");
    // PC-Q8: a DM or YTM reads as in the grid. "240" bps; "5.9" %; one place for a percentage.
    expect(rvCellText(number("240"), "bps")).toBe("240bps");
    expect(rvCellText(number("5.9"), "%")).toBe("5.9%");
    expect(rvCellText(number("6.72"), "%")).toBe("6.7%");
    expect(rvCellText(number("-0.5"), "%")).toBe("(0.5%)");
  });

  it("a text token is written as it is", () => {
    expect(rvCellText({ text: "1L Sr. Secd", kind: "text" })).toBe("1L Sr. Secd");
  });
});
