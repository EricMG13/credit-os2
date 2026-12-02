import { COVERAGE_COLUMNS, DEFAULT_COLUMN_KEYS } from "./columnChooser";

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

  // 5. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)

  // 6. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)

  // 7. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)

  it("8. keys are unique and numeric columns are flagged", () => {
    const keys = COVERAGE_COLUMNS.map((c) => c.key);
    expect(new Set(keys).size).toBe(keys.length);
    const numeric = (key: string) => COVERAGE_COLUMNS.find((c) => c.key === key)?.numeric;
    for (const key of ["dm3y", "netLev", "news"]) expect(numeric(key)).toBe(true);
    for (const key of ["issuer", "bics", "rating"]) expect(numeric(key)).toBe(false);
  });

  // 9. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)

  // 10. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
});
