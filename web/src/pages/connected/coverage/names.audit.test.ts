// S12.2 (E-CV-08): targets from SPEC-targets.md CV-027.
import { allColumns, columnLabel } from "./model";
import type { Coverage } from "../coverageData";
import { build, fact } from "./replyFixture";

const scorecard = (id: string, label: string): Coverage["fields"][number] => ({
  id,
  module: "CP-2",
  group: "Coverage data",
  label,
  kind: "number",
  series: "period",
});
const data = build(["a"], [fact("a", "cp-1/coverage-data/interest-cover", "2.00", "x")], {
  extraFields: [
    scorecard("cp-2/coverage-data/liquidity", "Liquidity"),
    scorecard("cp-2/coverage-data/interest-cover", "Interest cover"),
    scorecard("cp-2g/coverage-data/interest-cover-base", "interest cover (Base)"),
  ],
});
const labels = () => allColumns(data).map(columnLabel);

describe("E-CV-08 column names", () => {
  it("no two chooser entries share a label", () => {
    const seen = labels();
    expect(seen.filter((label, at) => seen.indexOf(label) !== at)).toEqual([]);
  });

  it("the CP-2 scorecard fields are told apart from the computed and CP-1 columns by name", () => {
    expect(labels()).toEqual(
      expect.arrayContaining([
        "Liquidity (cash + undrawn)",
        "Liquidity (Fundamental credit)",
        "Int cover",
        "Interest cover (Fundamental credit)",
      ]),
    );
    expect(labels()).not.toContain("Liquidity");
    expect(labels()).not.toContain("Interest cover");
  });

  it("the computed liquidity column is named for what it computes", () => {
    const found = allColumns(data).find((column) => column.id === "liquidity");
    expect(found && columnLabel(found)).toBe("Liquidity (cash + undrawn)");
  });
});

describe("a field whose own label already differs is left as written", () => {
  it("keeps 'interest cover (Base)' without a module suffix", () => {
    expect(labels()).toContain("interest cover (Base)");
  });
});
