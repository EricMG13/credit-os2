import { describe, expect, it } from "vitest";
import {
  allColumns,
  boundProblem,
  columnLabel,
  columnStats,
  deltaOf,
  filterRows,
  groupOf,
  LIQUIDITY,
  marketText,
  NO_FILTERS,
  ratingFilterValue,
  rowsOf,
  sortRows,
} from "./model";
import { build, CASH, fact, instrument, NET, REVENUE, UNDRAWN } from "./replyFixture";

function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("the fixture lacks this");
  return value;
}
const rowsFor = (data: ReturnType<typeof build>) => rowsOf(data, must(groupOf(data.periodGroups, null)));
const columnOf = (data: ReturnType<typeof build>, id: string) => must(allColumns(data).find((item) => item.id === id));
const keys = (rows: readonly { issuer: { key: string } }[]) => rows.map((row) => row.issuer.key);
const liquidityColumn = (data: ReturnType<typeof build>) => columnOf(data, LIQUIDITY);

const money = (issuer: string, cash: string, unit: string) => [
  fact(issuer, CASH, cash, unit),
  fact(issuer, UNDRAWN, "0", unit),
];

describe("R16-8: the group's statistics are over one unit", () => {
  const data = build(
    ["a", "b", "c", "d"],
    [...money("a", "100", "US$m"), ...money("b", "200", "US$m"), ...money("c", "300", "US$m"), ...money("d", "250", "EURm")],
  );
  it("names the cohort's unit and its members, and leaves the other unit out", () => {
    const found = columnStats(rowsFor(data), liquidityColumn(data));
    expect(found?.unit).toBe("US$m");
    expect(found?.members.map((member) => member.issuer)).toEqual(["a", "b", "c"]);
    expect(found?.stats?.median).toBe("200");
    expect(found?.stats?.q1).toBe("100");
    expect(found?.stats?.q3).toBe("300");
  });
});

describe("R16-9: a money measure's change is drawn as growth", () => {
  const data = () =>
    build(["a"], [
      fact("a", REVENUE, "100", "US$m", "FY2023", null),
      fact("a", REVENUE, "120", "US$m", "FY2024"),
    ]);
  it("draws +20.0% YoY for US$m 100 to 120, and judges it better", () => {
    const d = data();
    const found = deltaOf(must(rowsFor(d)[0]), d, REVENUE, "revenue", "YoY");
    expect(found?.text).toBe("+20.0% YoY");
    expect(found?.change).toBe("20");
    expect(found?.trend.word).toBe("better");
  });
  it("keeps the trend filter working on a money measure", () => {
    const d = data();
    const better = { ...NO_FILTERS, trend: { field: REVENUE, span: "YoY" as const, word: "better" as const } };
    expect(keys(filterRows(d, rowsFor(d), better))).toEqual(["a"]);
    const worse = { ...NO_FILTERS, trend: { field: REVENUE, span: "YoY" as const, word: "worse" as const } };
    expect(keys(filterRows(d, rowsFor(d), worse))).toEqual([]);
  });
  it("draws no change against a prior of zero (growth has no base)", () => {
    const d = build(["a"], [
      fact("a", REVENUE, "0", "US$m", "FY2023", null),
      fact("a", REVENUE, "120", "US$m", "FY2024"),
    ]);
    expect(deltaOf(must(rowsFor(d)[0]), d, REVENUE, "revenue", "YoY")).toBeNull();
  });
});

describe("L3: a prior period stated twice gives no change", () => {
  it("is null against 5.00x and 6.00x for the same earlier period", () => {
    const d = build(["a"], [
      fact("a", NET, "5.00", "x", "FY2023", null),
      fact("a", NET, "6.00", "x", "FY2023", null),
      fact("a", NET, "4.50", "x", "FY2024"),
    ]);
    expect(deltaOf(must(rowsFor(d)[0]), d, NET, "net leverage", "YoY")).toBeNull();
  });
  it("still draws the change against one prior figure: 5.00x to 4.50x is -0.50x YoY, better", () => {
    const d = build(["a"], [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x", "FY2024")]);
    const found = deltaOf(must(rowsFor(d)[0]), d, NET, "net leverage", "YoY");
    expect(found?.change).toBe("-0.5");
    expect(found?.trend.word).toBe("better");
  });
});

describe("R16-10: a range is in one unit", () => {
  const data = build(
    ["usd", "jpy", "usd2", "eur"],
    [...money("usd", "600", "US$m"), ...money("jpy", "600", "JPYm"), ...money("usd2", "500", "US$m"), ...money("eur", "100", "EURm")],
  );
  it("reads a range with no unit in any unit (R17-27, as the service); the rail always writes one", () => {
    const kept = filterRows(data, rowsFor(data), { ...NO_FILTERS, ranges: { [LIQUIDITY]: { min: "500", max: "" } } });
    expect(keys(kept)).toEqual(["usd", "jpy", "usd2"]);
  });
  it("reads a range that names its unit in that unit", () => {
    const kept = filterRows(data, rowsFor(data), {
      ...NO_FILTERS,
      ranges: { [LIQUIDITY]: { min: "500", max: "", unit: "JPYm" } },
    });
    expect(keys(kept)).toEqual(["jpy"]);
  });
  it("sorts the cohort's unit by value, then each other unit grouped by unit", () => {
    const rows = rowsFor(data);
    const column = liquidityColumn(data);
    expect(keys(sortRows(data, rows, column, "desc"))).toEqual(["usd", "usd2", "eur", "jpy"]);
    expect(keys(sortRows(data, rows, column, "asc"))).toEqual(["usd2", "usd", "eur", "jpy"]);
  });
});

describe("L2: a percent sign is accepted for yield only", () => {
  it("reads 5.4% as 5.4 for yield, and 1.40% as no figure for a DM", () => {
    expect(marketText({ text: "5.4%", unit: "%" }, "yield")).toBe("5.4");
    expect(marketText({ text: "1.40%", unit: "bps" }, "dm")).toBeNull();
    expect(marketText({ text: "1.40%", unit: "bps" }, "spread")).toBeNull();
    expect(marketText({ text: "140", unit: "bps" }, "dm")).toBe("140");
  });
  it("does not admit a DM written with % to a DM range", () => {
    const d = build(["a", "b"], [], {
      instruments: [
        instrument("a", 2, { dm: { text: "40", unit: "bps" } }),
        instrument("b", 3, { dm: { text: "1.40%", unit: "bps" } }),
      ],
    });
    const kept = filterRows(d, rowsFor(d), { ...NO_FILTERS, ranges: { dm: { min: "0", max: "50" } } });
    expect(keys(kept)).toEqual(["a"]);
  });
});

describe("L5: Index rtg sorts on the rating scale", () => {
  const rating = (composite: string, bucket: string) => ({
    composite, bucket, source: "market", instrument: null, agencies: [], unmapped: [],
  });
  const data = build(["w", "x", "y", "z", "n"], [], {
    ratings: {
      w: rating("CCC+", "CCC and below"),
      x: rating("BB", "BB"),
      y: rating("BBB-", "BBB and above"),
      z: rating("B-", "B"),
    },
  });
  it("puts the strongest first ascending and the weakest first descending; NR is last either way", () => {
    const column = columnOf(data, "rating");
    expect(keys(sortRows(data, rowsFor(data), column, "asc"))).toEqual(["y", "x", "z", "w", "n"]);
    expect(keys(sortRows(data, rowsFor(data), column, "desc"))).toEqual(["w", "z", "x", "y", "n"]);
  });
});

describe("L6: a bound the page cannot read is said and applied", () => {
  it("names a bound that is not a number, and admits nobody on it", () => {
    expect(boundProblem("5x")).toBe("not a number");
    expect(boundProblem("350bps")).toBe("not a number");
    expect(boundProblem("5.5")).toBeNull();
    expect(boundProblem("1,250")).toBeNull();
    expect(boundProblem("  ")).toBeNull();
    const d = build(["a"], [fact("a", NET, "6.53", "x")]);
    expect(filterRows(d, rowsFor(d), { ...NO_FILTERS, ranges: { [NET]: { min: "", max: "5x" } } })).toHaveLength(0);
    expect(filterRows(d, rowsFor(d), { ...NO_FILTERS, ranges: { [NET]: { min: "", max: "7" } } })).toHaveLength(1);
  });
});

describe("L8: fields that share a name carry their module's name", () => {
  it("labels every chooser column once", () => {
    const d = build(["a"], [], {
      extraFields: [
        { id: "cp-2a/coverage-data/interest-cover", module: "CP-2A", group: "Coverage data", label: "interest cover", kind: "number", series: "period" },
      ],
    });
    const labels = allColumns(d).map(columnLabel);
    expect(labels.filter((label, at) => labels.indexOf(label) !== at)).toEqual([]);
    expect(labels).toContain("Δ interest cover (Financial foundation) YoY");
    expect(labels).toContain("interest cover (Downside)");
    expect(labels).toContain("Int cover");
  });
  it("adds nothing where a name is not shared", () => {
    const labels = allColumns(build(["a"], [])).map(columnLabel);
    expect(labels).toContain("revenue");
    expect(labels).toContain("Δ revenue YoY");
  });
});

describe("R17 parity: a one-agency rating filter value is the rating without its watch mark", () => {
  const rating = (agencies: { agency: string; rating: string; date: string | null; watch?: string }[]) => ({
    composite: "BB", bucket: "BB", source: "market", instrument: null, agencies, unmapped: [],
  });
  it("strips the mark written in the rating, and says NR where the agency has none", () => {
    const held = rating([
      { agency: "Moody's", rating: "Ba2 *-", date: null, watch: "*-" },
      { agency: "S&P", rating: "BB-", date: null },
    ]);
    expect(ratingFilterValue(held, "moodys")).toBe("Ba2");
    expect(ratingFilterValue(held, "sp")).toBe("BB-");
    expect(ratingFilterValue(held, "fitch")).toBe("NR");
    expect(ratingFilterValue(undefined, "sp")).toBe("NR");
    expect(ratingFilterValue(held, "composite")).toBe("BB");
  });
  it("strips a mark that is held only in `watch`", () => {
    const held = rating([{ agency: "Moody's", rating: "Ba2", date: null, watch: "*-" }]);
    expect(ratingFilterValue(held, "moodys")).toBe("Ba2");
  });
});
