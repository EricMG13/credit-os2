import {
  COVERAGE_COLUMNS,
  DEFAULT_COLUMN_KEYS,
  chosenColumns,
  toggleColumn,
  type ColumnGroup,
  type CoverageColumn,
} from "./columnChooser";

const HEADERS = [
  "Issuer",
  "L1/L2",
  "L3",
  "Sub-Group",
  "Sector",
  "Rating",
  "Moody's",
  "S&P",
  "Fitch",
  "Index rtg",
  "RV book rating",
  "3Y DM",
  "Δ 1M",
  "YTM",
  "Net lev",
  "Δ Net lev YoY",
  "Total lev",
  "Cover",
  "Liquidity",
  "Size ($Mn)",
  "Margin",
  "Maturity",
  "Bid",
  "Ask",
  "Δ 1D",
  "Δ 1W",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "Loan Type",
  "Ranking",
  "Public/Private",
  "News",
];

describe("columnChooser", () => {
  it("catalogue is exactly the planned list in order", () => {
    expect(COVERAGE_COLUMNS.map((c: CoverageColumn) => c.header)).toEqual(HEADERS);
  });

  it("groups match the plan", () => {
    const by = (g: ColumnGroup) => COVERAGE_COLUMNS.filter((c) => c.group === g).map((c) => c.key);
    expect(by("issuer")).toEqual(["issuer"]);
    expect(by("sector")).toEqual(["bics", "subSector", "subGroup", "sector"]);
    expect(by("rating")).toEqual(["rating", "moodys", "sp", "fitch", "indexRating", "rvRating"]);
    expect(by("credit")).toEqual(["netLev", "netLevYoY", "totalLev", "cover", "liquidity"]);
    expect(by("news")).toEqual(["news"]);
    expect(by("market")).toHaveLength(34 - 1 - 4 - 6 - 5 - 1);
  });

  it("numeric flags", () => {
    const numeric = COVERAGE_COLUMNS.filter((c) => c.numeric).map((c) => c.key);
    expect(numeric).toEqual([
      "dm3y",
      "delta1m",
      "ytm",
      "netLev",
      "netLevYoY",
      "totalLev",
      "cover",
      "liquidity",
      "size",
      "margin",
      "bid",
      "ask",
      "delta1d",
      "delta1w",
      "delta3m",
      "delta6m",
      "delta1yr",
      "deltaYtd",
      "news",
    ]);
  });

  it("chosenColumns(null) is the ten default headers in order", () => {
    expect(chosenColumns(null).columns.map((c) => c.header)).toEqual([
      "Issuer",
      "L1/L2",
      "Rating",
      "3Y DM",
      "Δ 1M",
      "YTM",
      "Net lev",
      "Total lev",
      "Cover",
      "News",
    ]);
    expect(chosenColumns(null).unknown).toEqual([]);
    expect(DEFAULT_COLUMN_KEYS).toHaveLength(10);
  });

  it("unknown keys are kept by toggleColumn and reported by chosenColumns", () => {
    const toggled = toggleColumn(["zeta", "ytm", "alpha", "zeta"], "cover");
    expect(toggled).toEqual(["issuer", "ytm", "cover", "zeta", "alpha"]);
    expect(chosenColumns(toggled).unknown).toEqual(["zeta", "alpha"]);
    expect(toggleColumn(toggled, "zeta")).toEqual(["issuer", "ytm", "cover", "alpha"]);
  });

  it("a key the catalogue never offers cannot be added, only removed if saved", () => {
    expect(() => toggleColumn(null, "bogus")).toThrow(/not an offered column/);
    expect(() => toggleColumn(["ytm"], "seniorLev")).toThrow();
    expect(toggleColumn(["ytm", "bogus"], "bogus")).toEqual(["issuer", "ytm"]);
  });

  it("toggling issuer normalises and never removes it", () => {
    expect(toggleColumn(["ytm", "issuer"], "issuer")).toEqual(["issuer", "ytm"]);
    expect(toggleColumn([], "issuer")).toEqual(["issuer"]);
  });
});
