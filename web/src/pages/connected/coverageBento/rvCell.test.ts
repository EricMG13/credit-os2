import { displayNumber } from "@/utils/displayNumber";
import { isNotSupplied, rvCellText } from "./rvCell";
import type { RvCell } from "./rvCell";

const NOT_SUPPLIED: (RvCell | undefined)[] = [
  "#N/A N/A",
  "#N/A Field Not Applicable",
  "#NAME?",
  "#VALUE!",
  "#REF!",
  "#DIV/0!",
  null,
  undefined,
  "",
  "  ",
  "-",
  "–",
  "—",
];

describe("rvCell", () => {
  it.each(NOT_SUPPLIED)("treats %j as not supplied and draws a dash", (value) => {
    expect(isNotSupplied(value)).toBe(true);
    expect(rvCellText(value)).toBe("–");
  });

  it("treats a real zero as supplied", () => {
    expect(isNotSupplied("0")).toBe(false);
    expect(rvCellText("0")).toBe("0");
  });

  it("draws supplied figures through the table notation", () => {
    expect(rvCellText("342.7")).toBe("342.7");
    expect(displayNumber("-0.0625", null, "table")).toBe("(0.0625)");
    expect(rvCellText("-0.0625")).toBe("(0.0625)");
    expect(rvCellText("30-Mar-29")).toBe("30-Mar-29");
    expect(rvCellText("1309.2")).toBe("1,309.2");
  });
});
