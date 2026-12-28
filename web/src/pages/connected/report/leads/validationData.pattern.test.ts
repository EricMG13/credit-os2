// The count-clause pattern must load in browsers older than Chrome/Edge 125 and Node 24:
// no inline regex modifier `(?-i:`; the capital-letter check is made in code.
import { readFileSync } from "node:fs";
import path from "node:path";
import { withoutCounts } from "./validationData";

describe("COUNT_CLAUSE pattern", () => {
  it("does not use the inline modifier syntax", () => {
    const source = readFileSync(path.join(import.meta.dirname, "validationData.ts"), "utf8");
    expect(source).not.toContain("(?-i");
  });

  it("cuts a bracketed clause before a capital letter, keeps one before a lowercase word", () => {
    expect(withoutCounts("(Material: 2) Remaining text")).toBe("Remaining text");
    expect(withoutCounts("(Material: 2) remain open")).toBe("(Material: 2) remain open");
    expect(withoutCounts("(Material: 2), of which")).toBe("(Material: 2), of which");
    expect(withoutCounts("(Critical Issues: 1 (blocking))")).toBe("");
    expect(withoutCounts("Critical Issues: 1. Next sentence")).toBe("Next sentence");
  });
});
