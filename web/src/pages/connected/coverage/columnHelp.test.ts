import { describe, expect, it } from "vitest";
import { columnHelp } from "./columnHelp";
import { allColumns, type Column } from "./model";
import { build, NET, REVENUE } from "./replyFixture";

const data = build(["a"], []);
const column = (id: string): Column => {
  const found = allColumns(data).find((item) => item.id === id);
  if (!found) throw new Error(`no column ${id}`);
  return found;
};

describe("columnHelp", () => {
  it("draws the dot's two bounds and the median marks for net leverage", () => {
    expect(columnHelp(column(`fact:${NET}`), data.market)).toBe(
      "A dot marks 5.5x–7.0x (amber) or 7.0x and above (red). △ above · ▽ below · ○ at the group median (computed; three or more).",
    );
  });

  it("draws the median marks only for a numeric field with no band", () => {
    expect(columnHelp(column(`fact:${REVENUE}`), data.market)).toBe(
      "△ above · ▽ below · ○ at the group median (computed; three or more).",
    );
  });

  it("explains liquidity, the rating, the DM marks and a change", () => {
    expect(columnHelp(column("liquidity"), data.market)).toContain(
      "cash + undrawn committed facilities",
    );
    expect(columnHelp(column("rating"), data.market)).toBe(
      "c = computed: the composite of the agency ratings.",
    );
    expect(columnHelp(column("mkt:dm"), data.market)).toContain(
      "same seniority, tenor, rating bucket and currency",
    );
    expect(columnHelp(column(`delta:${REVENUE}`), data.market)).toContain("Money shows growth");
  });

  it("says the change badge is grey for an uncovered measure, a leverage at or below zero, or a negative cover (L2)", () => {
    expect(columnHelp(column(`delta:${NET}`), data.market)).toContain(
      "Green better, red worse; grey for a measure the badge colours do not cover, a leverage at or below zero, or a negative cover. Money shows growth, others the difference.",
    );
  });

  it("is null for a column with nothing to explain, and for a non-numeric field", () => {
    for (const id of ["issuer", "sector", "agency:sp", "news", "mkt:size"])
      expect(columnHelp(column(id), data.market)).toBeNull();
    expect(
      columnHelp(
        { id: "fact:x", label: "x", numeric: false, field: "x", fieldLabel: "x" },
        data.market,
      ),
    ).toBeNull();
  });

  it("reads the defaults with no market", () => {
    expect(columnHelp(column(`fact:${NET}`), null)).toContain("5.5x–7.0x");
  });
});
