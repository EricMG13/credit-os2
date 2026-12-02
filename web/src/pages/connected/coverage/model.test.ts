import { describe, expect, it } from "vitest";
import {
  agencyOrder,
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
  shownIn,
  sortRows,
} from "./model";
import { build, CASH, fact, instrument, NET, REVENUE, UNDRAWN, type Rating } from "./replyFixture";

function must<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) throw new Error("the fixture lacks this");
  return value;
}
const rowsFor = (data: ReturnType<typeof build>) =>
  rowsOf(data, must(groupOf(data.periodGroups, null)));
const columnOf = (data: ReturnType<typeof build>, id: string) =>
  must(allColumns(data).find((item) => item.id === id));
const keys = (rows: readonly { issuer: { key: string } }[]) => rows.map((row) => row.issuer.key);
const liquidityColumn = (data: ReturnType<typeof build>) => columnOf(data, LIQUIDITY);

const money = (issuer: string, cash: string, unit: string) => [
  fact(issuer, CASH, cash, unit),
  fact(issuer, UNDRAWN, "0", unit),
];

describe("R16-8: the group's statistics are over one unit", () => {
  const data = build(
    ["a", "b", "c", "d"],
    [
      ...money("a", "100", "US$m"),
      ...money("b", "200", "US$m"),
      ...money("c", "300", "US$m"),
      ...money("d", "250", "EURm"),
    ],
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
    build(
      ["a"],
      [
        fact("a", REVENUE, "100", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m", "FY2024"),
      ],
    );
  it("draws +20.0% YoY for US$m 100 to 120, and judges it better", () => {
    const d = data();
    const found = deltaOf(must(rowsFor(d)[0]), d, REVENUE, "revenue", "YoY");
    expect(found?.text).toBe("+20.0% YoY");
    expect(found?.change).toBe("20");
    expect(found?.trend.word).toBe("better");
  });
  it("keeps the trend filter working on a money measure", () => {
    const d = data();
    const better = {
      ...NO_FILTERS,
      trend: { field: REVENUE, span: "YoY" as const, word: "better" as const },
    };
    expect(keys(filterRows(d, rowsFor(d), better))).toEqual(["a"]);
    const worse = {
      ...NO_FILTERS,
      trend: { field: REVENUE, span: "YoY" as const, word: "worse" as const },
    };
    expect(keys(filterRows(d, rowsFor(d), worse))).toEqual([]);
  });
  it("draws no change against a prior of zero (growth has no base)", () => {
    const d = build(
      ["a"],
      [
        fact("a", REVENUE, "0", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m", "FY2024"),
      ],
    );
    expect(deltaOf(must(rowsFor(d)[0]), d, REVENUE, "revenue", "YoY")).toBeNull();
  });
});

describe("L3: a prior period stated twice gives no change", () => {
  it("is null against 5.00x and 6.00x for the same earlier period", () => {
    const d = build(
      ["a"],
      [
        fact("a", NET, "5.00", "x", "FY2023", null),
        fact("a", NET, "6.00", "x", "FY2023", null),
        fact("a", NET, "4.50", "x", "FY2024"),
      ],
    );
    expect(deltaOf(must(rowsFor(d)[0]), d, NET, "net leverage", "YoY")).toBeNull();
  });
  it("still draws the change against one prior figure: 5.00x to 4.50x is -0.50x YoY, better", () => {
    const d = build(
      ["a"],
      [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x", "FY2024")],
    );
    const found = deltaOf(must(rowsFor(d)[0]), d, NET, "net leverage", "YoY");
    expect(found?.change).toBe("-0.5");
    expect(found?.trend.word).toBe("better");
  });
});

describe("R16-10: a range is in one unit", () => {
  const data = build(
    ["usd", "jpy", "usd2", "eur"],
    [
      ...money("usd", "600", "US$m"),
      ...money("jpy", "600", "JPYm"),
      ...money("usd2", "500", "US$m"),
      ...money("eur", "100", "EURm"),
    ],
  );
  it("reads a range with no unit in any unit (R17-27, as the service); the rail always writes one", () => {
    const kept = filterRows(data, rowsFor(data), {
      ...NO_FILTERS,
      ranges: { [LIQUIDITY]: { min: "500", max: "" } },
    });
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
    const kept = filterRows(d, rowsFor(d), {
      ...NO_FILTERS,
      ranges: { dm: { min: "0", max: "50" } },
    });
    expect(keys(kept)).toEqual(["a"]);
  });
});

// PC-Q18: the rating column is headed "Composite rating" (id `rating` unchanged).
describe("L5: Composite rating sorts on the rating scale", () => {
  const rating = (composite: string, bucket: string) => ({
    composite,
    bucket,
    source: "market",
    instrument: null,
    agencies: [],
    unmapped: [],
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
    expect(
      filterRows(d, rowsFor(d), { ...NO_FILTERS, ranges: { [NET]: { min: "", max: "5x" } } }),
    ).toHaveLength(0);
    expect(
      filterRows(d, rowsFor(d), { ...NO_FILTERS, ranges: { [NET]: { min: "", max: "7" } } }),
    ).toHaveLength(1);
  });
});

describe("L8: fields that share a name carry their module's name", () => {
  it("labels every chooser column once", () => {
    const d = build(["a"], [], {
      extraFields: [
        {
          id: "cp-2a/coverage-data/interest-cover",
          module: "CP-2A",
          group: "Coverage data",
          label: "interest cover",
          kind: "number",
          series: "period",
        },
      ],
    });
    const labels = allColumns(d).map(columnLabel);
    expect(labels.filter((label, at) => labels.indexOf(label) !== at)).toEqual([]);
    // PC-Q18, S6-Q29: CP-1's own Δ column is "Δ Int cover YoY" by id; CP-2A's keeps its module name.
    expect(labels).toContain("Δ Int cover YoY");
    expect(labels).toContain("Δ interest cover (Downside) YoY");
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
  const rating = (
    agencies: { agency: string; rating: string; date: string | null; watch?: string }[],
  ) => ({
    composite: "BB",
    bucket: "BB",
    source: "market",
    instrument: null,
    agencies,
    unmapped: [],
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

describe("R16-15: a Δ column sorts on the figure it draws", () => {
  const deltaColumn = (data: ReturnType<typeof build>, field: string) =>
    columnOf(data, `delta:${field}`);
  const order = (data: ReturnType<typeof build>, field: string, dir: "asc" | "desc") =>
    keys(sortRows(data, rowsFor(data), deltaColumn(data, field), dir));

  it("orders a money Δ by growth, not by the change in currency units (hand key: +5.0%, +20.0%, +200.0%)", () => {
    // a 100 to 120 US$m is +20.0% (change 20); b 1000 to 1050 US$m is +5.0% (change 50);
    // c 10 to 30 EUR millions is +200.0% (change 20, another currency: after the cohort's).
    const data = build(
      ["a", "b", "c"],
      [
        fact("a", REVENUE, "100", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m", "FY2024"),
        fact("b", REVENUE, "1000", "US$m", "FY2023", null),
        fact("b", REVENUE, "1050", "US$m", "FY2024"),
        fact("c", REVENUE, "10", "EUR millions", "FY2023", null),
        fact("c", REVENUE, "30", "EUR millions", "FY2024"),
      ],
    );
    expect(order(data, REVENUE, "asc")).toEqual(["b", "a", "c"]);
    expect(order(data, REVENUE, "desc")).toEqual(["a", "b", "c"]);
  });

  it("compares growth exactly, though the change in units says the opposite", () => {
    // b: 3000000000000000000 to 4000000000000000000 is exactly 1/3 (change 1000000000000000000);
    // a: 30 to 40.000000000000000001 is a little over 1/3 (change a little over 10). Both draw +33.3%.
    // By growth b is below a; by the change in units, and as doubles, a would not be above b.
    const data = build(
      ["a", "b"],
      [
        fact("a", REVENUE, "30", "US$m", "FY2023", null),
        fact("a", REVENUE, "40.000000000000000001", "US$m", "FY2024"),
        fact("b", REVENUE, "3000000000000000000", "US$m", "FY2023", null),
        fact("b", REVENUE, "4000000000000000000", "US$m", "FY2024"),
      ],
    );
    expect(order(data, REVENUE, "asc")).toEqual(["b", "a"]);
    expect(order(data, REVENUE, "desc")).toEqual(["a", "b"]);
  });

  it("orders a multiple's Δ by the drawn change and puts a row with no Δ last either way", () => {
    // a 5.00x to 4.50x is (0.50x); b 4.00x to 4.75x is +0.75x; c has no earlier figure.
    const data = build(
      ["c", "a", "b"],
      [
        fact("c", NET, "3.00", "x"),
        fact("a", NET, "5.00", "x", "FY2023", null),
        fact("a", NET, "4.50", "x"),
        fact("b", NET, "4.00", "x", "FY2023", null),
        fact("b", NET, "4.75", "x"),
      ],
    );
    expect(order(data, NET, "asc")).toEqual(["a", "b", "c"]);
    expect(order(data, NET, "desc")).toEqual(["b", "a", "c"]);
  });
});

describe("R16-16: a Δ is computed from two figures, which it names", () => {
  it("names the periods and figures a money growth used", () => {
    const data = build(
      ["a"],
      [
        fact("a", REVENUE, "100", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m", "FY2024"),
      ],
    );
    const shown = shownIn(data, must(rowsFor(data)[0]), columnOf(data, `delta:${REVENUE}`));
    expect(shown.computedFrom).toBe("computed from FY24 $120m and FY23 $100m");
  });

  it("names the figures a multiple's change used", () => {
    const data = build(
      ["a"],
      [fact("a", NET, "5.00", "x", "FY2023", null), fact("a", NET, "4.50", "x", "FY2024")],
    );
    const shown = shownIn(data, must(rowsFor(data)[0]), columnOf(data, `delta:${NET}`));
    expect(shown.computedFrom).toBe("computed from FY24 4.50x and FY23 5.00x");
  });

  it("names nothing where there is no Δ", () => {
    const data = build(["a"], [fact("a", NET, "4.50", "x")]);
    const shown = shownIn(data, must(rowsFor(data)[0]), columnOf(data, `delta:${NET}`));
    expect(shown.text).toBe("–");
    expect(shown.computedFrom).toBeUndefined();
  });
});

describe("B4: 3Y size is a money amount in the instrument's currency", () => {
  const data = () =>
    build(["a", "b", "c"], [], {
      instruments: [
        instrument("a", 1, { size: { text: "600" }, currency: "USD" }),
        instrument("b", 2, { size: { text: "500" }, currency: "EUR" }),
        instrument("c", 3, { size: { text: "400" }, currency: "USD" }),
      ],
    });

  it("draws each size with its currency", () => {
    const d = data();
    const column = columnOf(d, "mkt:size");
    expect(rowsFor(d).map((row) => shownIn(d, row, column).text)).toEqual([
      "600 USD",
      "500 EUR",
      "400 USD",
    ]);
  });

  it("sorts within the commonest currency first, the other currency after it", () => {
    const d = data();
    expect(keys(sortRows(d, rowsFor(d), columnOf(d, "mkt:size"), "asc"))).toEqual(["c", "a", "b"]);
    expect(keys(sortRows(d, rowsFor(d), columnOf(d, "mkt:size"), "desc"))).toEqual(["a", "c", "b"]);
  });
});

describe("B6: an agency's ratings sort on that agency's scale", () => {
  const moodys = (rating: string) =>
    ({
      composite: "B",
      bucket: "B",
      source: "market",
      instrument: null,
      unmapped: [],
      agencies: [{ agency: "Moody's", rating, date: "2026-11-30" }],
    }) as unknown as Rating;
  const data = () =>
    build(["a", "b", "c", "d"], [], {
      ratings: { a: moodys("B1"), b: moodys("Ba1"), c: moodys("B3"), d: moodys("Ba3") },
    });

  it("orders the Moody's column Ba1, Ba3, B1, B3 (not as text: B1 and B3 first)", () => {
    const d = data();
    const column = columnOf(d, "agency:moodys");
    expect(keys(sortRows(d, rowsFor(d), column, "asc"))).toEqual(["b", "d", "a", "c"]);
    expect(keys(sortRows(d, rowsFor(d), column, "desc"))).toEqual(["c", "a", "d", "b"]);
  });

  it("orders the chips' values on the scale, an unrated issuer's NR last", () => {
    expect(["NR", "B1", "Ba3", "B3", "Ba1"].sort(agencyOrder("moodys"))).toEqual([
      "Ba1",
      "Ba3",
      "B1",
      "B3",
      "NR",
    ]);
    expect(["B-", "NR", "BBB+", "BB"].sort(agencyOrder("sp"))).toEqual(["BBB+", "BB", "B-", "NR"]);
  });
});
