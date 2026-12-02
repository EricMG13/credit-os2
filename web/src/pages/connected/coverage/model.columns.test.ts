import {
  allColumns,
  columnLabel,
  DEFAULT_COLUMNS,
  F_COVER,
  F_GROSS,
  F_NET,
  F_SECURED,
} from "./model";
import type { Coverage } from "../coverageData";
import { build, fact } from "./replyFixture";

const extra = (id: string, label: string): Coverage["fields"][number] => ({
  id,
  module: "CP-1",
  group: "Coverage data",
  label,
  kind: "number",
  series: "period",
});
const data = build(
  ["a"],
  [F_NET, F_GROSS, F_SECURED, F_COVER].map((id) => fact("a", id, "2.00", "x")),
  {
    extraFields: [extra(F_GROSS, "gross leverage"), extra(F_SECURED, "secured leverage")],
  },
);
const headingOf = (id: string) => {
  const column = allColumns(data).find((item) => item.id === id);
  if (!column) throw new Error(`no column ${id}`);
  return columnLabel(column);
};

describe("S6-C2 credit columns (3.1, PC-Q18, G-24)", () => {
  it("the thirteen defaults, in order; liquidity is out but still choosable", () => {
    expect(DEFAULT_COLUMNS).toEqual([
      "issuer",
      "sector",
      "rating",
      "mkt:dm",
      `fact:${F_NET}`,
      `delta:${F_NET}`,
      `fact:${F_GROSS}`,
      `delta:${F_GROSS}`,
      `fact:${F_SECURED}`,
      `delta:${F_SECURED}`,
      `fact:${F_COVER}`,
      `delta:${F_COVER}`,
      "news",
    ]);
    expect(allColumns(data).some((column) => column.id === "liquidity")).toBe(true);
  });

  it("headings", () => {
    expect(headingOf("rating")).toBe("Composite rating");
    expect(headingOf(`fact:${F_NET}`)).toBe("Net lev");
    expect(headingOf(`delta:${F_NET}`)).toBe("Δ Net lev YoY");
    expect(headingOf(`fact:${F_GROSS}`)).toBe("Total lev");
    expect(headingOf(`delta:${F_GROSS}`)).toBe("Δ Total lev YoY");
    expect(headingOf(`fact:${F_SECURED}`)).toBe("Secured lev");
    expect(headingOf(`delta:${F_SECURED}`)).toBe("Δ Secured lev YoY");
    expect(headingOf(`fact:${F_COVER}`)).toBe("Int cover");
    expect(headingOf(`delta:${F_COVER}`)).toBe("Δ Int cover YoY");
  });

  it("CP-1's Δ cover heading stays Δ Int cover YoY when CP-2A also writes interest cover", () => {
    const shared = build(["a"], [fact("a", F_COVER, "2.00", "x")], {
      extraFields: [
        extra(F_COVER, "interest cover"),
        { ...extra("cp-2a/coverage-data/interest-cover", "interest cover"), module: "CP-2A" },
      ],
    });
    const heading = (id: string) => {
      const column = allColumns(shared).find((item) => item.id === id);
      if (!column) throw new Error(`no column ${id}`);
      return columnLabel(column);
    };
    expect(heading(`delta:${F_COVER}`)).toBe("Δ Int cover YoY");
  });
});
