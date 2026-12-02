import {
  COVERAGE_COLUMNS,
  DEFAULT_COLUMN_KEYS,
  chosenColumns,
  toggleColumn,
} from "./columnChooser";

const DEFAULT_KEYS = [
  "issuer",
  "bics",
  "rating",
  "dm3y",
  "delta1m",
  "ytm",
  "netLev",
  "totalLev",
  "cover",
  "news",
];

const headers = (columns: readonly { header: string }[]) => columns.map((c) => c.header);

describe("columnChooser answer key", () => {
  it("1. the default columns, in catalogue order", () => {
    const byKey = (key: string) => COVERAGE_COLUMNS.find((c) => c.key === key)?.header;
    expect(DEFAULT_COLUMN_KEYS.map(byKey)).toEqual([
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
    expect(DEFAULT_COLUMN_KEYS).toEqual(DEFAULT_KEYS);
  });

  it("2. offers no identifier, match key, prose or senior leverage column", () => {
    for (const { header } of COVERAGE_COLUMNS) {
      expect(header).not.toMatch(/senior/i);
      expect(header).not.toMatch(/bloomberg/i);
      expect(header).not.toMatch(/figi/i);
      expect(header).not.toMatch(/borrower/i);
      expect(header).not.toMatch(/^company$/i);
      expect(header).not.toMatch(/description/i);
      expect(header).not.toContain("DM 1M");
    }
  });

  it("3. the optional columns are present and not default", () => {
    for (const header of [
      "Moody's",
      "S&P",
      "Fitch",
      "Index rtg",
      "Sector",
      "Liquidity",
      "Δ Net lev YoY",
    ]) {
      const column = COVERAGE_COLUMNS.find((c) => c.header === header);
      expect(column).toBeDefined();
      expect(column?.isDefault).toBe(false);
    }
  });

  it("4. exactly one column is pinned: issuer", () => {
    expect(COVERAGE_COLUMNS.filter((c) => c.pinned).map((c) => c.key)).toEqual(["issuer"]);
  });

  it("5. a chosen set comes back in catalogue order with Issuer first", () => {
    const chosen = chosenColumns(["moodys", "dm3y"]);
    expect(headers(chosen.columns)).toEqual(["Issuer", "Moody's", "3Y DM"]);
    expect(chosen.unknown).toEqual([]);
  });

  it("6. duplicates collapse and unknown keys are reported, not drawn", () => {
    const chosen = chosenColumns(["ytm", "bogus", "ytm", "issuer"]);
    expect(headers(chosen.columns)).toEqual(["Issuer", "YTM"]);
    expect(chosen.unknown).toEqual(["bogus"]);
  });

  it("7. toggling against the defaults", () => {
    expect(toggleColumn(null, "moodys")).toEqual([
      "issuer",
      "bics",
      "rating",
      "moodys",
      "dm3y",
      "delta1m",
      "ytm",
      "netLev",
      "totalLev",
      "cover",
      "news",
    ]);
    expect(toggleColumn(null, "news")).toEqual(DEFAULT_KEYS.filter((k) => k !== "news"));
    expect(toggleColumn(null, "issuer")).toEqual(DEFAULT_KEYS);
  });

  it("8. keys are unique and numeric columns are flagged", () => {
    const keys = COVERAGE_COLUMNS.map((c) => c.key);
    expect(new Set(keys).size).toBe(keys.length);
    const numeric = (key: string) => COVERAGE_COLUMNS.find((c) => c.key === key)?.numeric;
    for (const key of ["dm3y", "netLev", "news"]) expect(numeric(key)).toBe(true);
    for (const key of ["issuer", "bics", "rating"]) expect(numeric(key)).toBe(false);
  });

  it("9. an explicit empty choice is honoured: Issuer only", () => {
    const chosen = chosenColumns([]);
    expect(headers(chosen.columns)).toEqual(["Issuer"]);
    expect(chosen.unknown).toEqual([]);
  });

  it("10. toggling keeps unknown keys after the known ones, in the order given", () => {
    expect(toggleColumn(["ytm", "bogus"], "cover")).toEqual(["issuer", "ytm", "cover", "bogus"]);
  });
});
