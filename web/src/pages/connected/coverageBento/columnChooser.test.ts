import { COVERAGE_COLUMNS, type ColumnGroup } from "./columnChooser";

const ids = (group: ColumnGroup) =>
  COVERAGE_COLUMNS.filter((c) => c.group === group).map((c) => c.key);

describe("columnChooser catalogue (3.5)", () => {
  it("lists the thirty-nine columns in the chooser's order", () => {
    expect(COVERAGE_COLUMNS.map((c) => c.key)).toEqual([
      "issuer",
      "rv:bics",
      "rv:l3",
      "rv:sub-group",
      "sector",
      "rating",
      "agency:moodys",
      "agency:sp",
      "agency:fitch",
      "rv:rating",
      "mkt:dm",
      "rv:delta-1m",
      "mkt:yield",
      "fact:cp-1/coverage-data/net-leverage",
      "delta:cp-1/coverage-data/net-leverage",
      "fact:cp-1/coverage-data/gross-leverage",
      "delta:cp-1/coverage-data/gross-leverage",
      "fact:cp-1/coverage-data/secured-leverage",
      "delta:cp-1/coverage-data/secured-leverage",
      "fact:cp-1/coverage-data/interest-cover",
      "delta:cp-1/coverage-data/interest-cover",
      "liquidity",
      "mkt:size",
      "mkt:price",
      "mkt:spread",
      "rv:margin",
      "rv:maturity",
      "rv:bid",
      "rv:ask",
      "rv:delta-1d",
      "rv:delta-1w",
      "rv:delta-3m",
      "rv:delta-6m",
      "rv:delta-1yr",
      "rv:delta-ytd",
      "rv:loan-type",
      "rv:ranking",
      "rv:public-private",
      "news",
    ]);
  });

  it("groups", () => {
    expect(ids("issuer")).toEqual(["issuer"]);
    expect(ids("sector")).toEqual(["rv:bics", "rv:l3", "rv:sub-group", "sector"]);
    expect(ids("rating")).toEqual([
      "rating",
      "agency:moodys",
      "agency:sp",
      "agency:fitch",
      "rv:rating",
    ]);
    expect(ids("credit")).toHaveLength(9);
    expect(ids("news")).toEqual(["news"]);
    expect(ids("market")).toHaveLength(39 - 1 - 4 - 5 - 9 - 1);
  });

  it("the book's date, text and rating-text columns are not numeric; its figures are", () => {
    const numeric = new Set(COVERAGE_COLUMNS.filter((c) => c.numeric).map((c) => c.key));
    for (const id of [
      "rv:maturity",
      "rv:loan-type",
      "rv:ranking",
      "rv:public-private",
      "rv:rating",
    ])
      expect(numeric.has(id)).toBe(false);
    for (const id of ["rv:margin", "rv:bid", "rv:ask", "rv:delta-1m", "rv:delta-ytd", "mkt:size"])
      expect(numeric.has(id)).toBe(true);
  });

  it("offers the price and spread columns the RV book leaves empty, in no default", () => {
    for (const id of ["mkt:price", "mkt:spread"]) {
      expect(COVERAGE_COLUMNS.find((c) => c.key === id)?.isDefault).toBe(false);
    }
  });
});
