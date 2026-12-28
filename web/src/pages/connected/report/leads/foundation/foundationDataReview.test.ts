// S7-T5b fix round 1 (review of bdcc8fda): the first level keeps a written Adjusted row's reason,
// a period with neither number carries its stated gap, and capital-structure duplicates and
// shape failures are stated reasons. Expected values are the handoff's own words, hand-worked.
// Mutated entries are not real handoffs; each test says what it changed.
import { describe, expect, it } from "vitest";
import { addRow, edited } from "../fixtures/mutations";
import { proofHandoff } from "../proof.fixture";
import { capitalStructure, cashLadder } from "./foundationData";

const T44 = "T4.4 Income statement";
const first = (entry: ReturnType<typeof proofHandoff>) =>
  cashLadder(entry)?.steps.find((step) => step.key === "ebitda");

describe("first level when T4.4 writes an Adjusted row that cannot be read", () => {
  it("two EBITDA (Adjusted) rows: the more-than-one-row gap, no Reported or Coverage value", () => {
    const entry = addRow(
      addRow(proofHandoff("CP-1"), T44, [
        "EBITDA (Adjusted)",
        "410",
        "520",
        "USD millions",
        "x",
        "y",
      ]),
      T44,
      ["EBITDA (Adjusted)", "411", "521", "USD millions", "x", "y"],
    );
    const step = first(entry);
    expect(step?.absent).toContain("more than one row");
    expect(step?.bases?.every((basis) => basis === null)).toBe(true);
    expect(step?.values.every((value) => value.cell?.kind !== "number")).toBe(true);
  });

  it("an Adjusted row in another unit: the another-unit gap, no fallback", () => {
    const entry = addRow(proofHandoff("CP-1"), T44, [
      "EBITDA (Adjusted)",
      "410",
      "520",
      "EUR millions",
      "x",
      "y",
    ]);
    const step = first(entry);
    expect(step?.absent).toContain("another unit");
    expect(step?.bases?.every((basis) => basis === null)).toBe(true);
    expect(step?.values.every((value) => value.cell?.kind !== "number")).toBe(true);
  });
});

describe("first level when neither number exists for a period", () => {
  it("FY2024 is the Coverage EBITDA adjusted gap with its reason", () => {
    const entry = edited(proofHandoff("CP-1"), (table, heading) =>
      heading === T44 ? { ...table, rows: [] } : table,
    );
    const cell = first(entry)?.values.find((value) => value.label === "FY2024")?.cell;
    expect(cell).toEqual({
      kind: "gap",
      text: "Not supplied: adjusted EBITDA is not stated in the results table",
      reason: "adjusted EBITDA is not stated in the results table",
    });
  });
});

describe("capitalStructure duplicates and shape", () => {
  it("a field written in two rows is a stated more-than-one-row reason, not null", () => {
    const entry = addRow(proofHandoff("CP-1"), "Coverage data", [
      "enterprise value",
      "FY2024",
      "2750",
      "US$m",
      "x",
    ]);
    const cell = capitalStructure(entry)?.enterpriseValue?.cell;
    expect(cell?.kind).toBe("gap");
    expect(cell?.kind === "gap" && cell.reason).toContain("more than one row");
  });

  it("a Coverage table missing a column gives every field its shape reason", () => {
    const entry = edited(proofHandoff("CP-1"), (table, heading) =>
      heading === "Coverage data"
        ? { ...table, headers: table.headers.map((h) => (h === "Basis" ? "Notes" : h)) }
        : table,
    );
    const read = capitalStructure(entry);
    for (const field of [
      read?.enterpriseValue,
      read?.enterpriseValueBasis,
      read?.enterpriseValueDate,
      read?.equityValue,
      read?.equityValueBasis,
    ]) {
      expect(field?.cell.kind).toBe("gap");
      expect(field?.cell.kind === "gap" && field.cell.reason).toContain("not in a shape");
    }
  });
});
