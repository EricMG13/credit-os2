// Re-keyed to R16 ids, L-R16; O-18 revised, 2026-12-02 (phase-c-plan.md 3.5 and 6.2).
// The fields of a column keep the names the file has today (key, header, isDefault, pinned, numeric);
// only the ids change. Ids: `F_NET`, `F_GROSS`, `F_SECURED` and `F_COVER` are written out
// (coverage/model.ts:39-42), not imported, so the key does not depend on production values.
import { COVERAGE_COLUMNS, DEFAULT_COLUMN_KEYS } from "./columnChooser";

const NET = "cp-1/coverage-data/net-leverage"; // coverage/model.ts:39
const GROSS = "cp-1/coverage-data/gross-leverage"; // coverage/model.ts:40
const SECURED = "cp-1/coverage-data/secured-leverage"; // coverage/model.ts:41
const COVER = "cp-1/coverage-data/interest-cover"; // coverage/model.ts:42

// 3.5: issuer, rv:bics, rating, mkt:dm, rv:delta-1m, mkt:yield, the eight credit ids of 3.1, news.
// Headings: 3.5's table and 3.1's table (PC-Q18: "Composite rating", "Int cover").
const DEFAULTS: readonly (readonly [string, string])[] = [
  ["issuer", "Issuer"],
  ["rv:bics", "L1/L2"],
  ["rating", "Composite rating"],
  ["mkt:dm", "3Y DM"],
  ["rv:delta-1m", "Δ 1M"],
  ["mkt:yield", "YTM"],
  [`fact:${NET}`, "Net lev"],
  [`delta:${NET}`, "Δ Net lev YoY"],
  [`fact:${GROSS}`, "Total lev"],
  [`delta:${GROSS}`, "Δ Total lev YoY"],
  [`fact:${SECURED}`, "Secured lev"],
  [`delta:${SECURED}`, "Δ Secured lev YoY"],
  [`fact:${COVER}`, "Int cover"],
  [`delta:${COVER}`, "Δ Int cover YoY"],
  ["news", "News"],
];

const column = (id: string) => COVERAGE_COLUMNS.find((c) => c.key === id);

describe("columnChooser answer key", () => {
  it("1. the fifteen default columns, ids and headings, in order", () => {
    expect(DEFAULT_COLUMN_KEYS).toEqual(DEFAULTS.map(([id]) => id));
    expect(DEFAULT_COLUMN_KEYS).toHaveLength(15);
    expect(DEFAULT_COLUMN_KEYS.map((id) => column(id)?.header)).toEqual(
      DEFAULTS.map(([, heading]) => heading),
    );
    // every column flagged default is in the list, and only those
    expect(COVERAGE_COLUMNS.filter((c) => c.isDefault).map((c) => c.key)).toEqual(
      DEFAULTS.map(([id]) => id),
    );
  });

  it("2. offers no identifier, match key or prose column, and a default Secured lev column is present", () => {
    for (const { header } of COVERAGE_COLUMNS) {
      expect(header).not.toMatch(/senior/i);
      expect(header).not.toMatch(/bloomberg/i);
      expect(header).not.toMatch(/figi/i);
      expect(header).not.toMatch(/borrower/i);
      expect(header).not.toMatch(/^company$/i);
      expect(header).not.toMatch(/description/i);
      expect(header).not.toContain("DM 1M");
    }
    const secured = COVERAGE_COLUMNS.filter((c) => c.header === "Secured lev");
    expect(secured.map((c) => c.key)).toEqual([`fact:${SECURED}`]);
    expect(secured[0]?.isDefault).toBe(true);
  });

  it("3. Moody's, S&P, Fitch, Index rtg, Run sector and Liquidity are present and not default", () => {
    const optional: readonly (readonly [string, string])[] = [
      ["agency:moodys", "Moody's"],
      ["agency:sp", "S&P"],
      ["agency:fitch", "Fitch"],
      ["rv:rating", "Index rtg"], // 3.5: one column for index and RV rating (PC-Q7)
      ["sector", "Run sector"], // 3.5: "Run sector (proposed; was Sector)"
      ["liquidity", "Liquidity"],
    ];
    for (const [id, heading] of optional) {
      const found = column(id);
      expect(found).toBeDefined();
      expect(found?.header).toBe(heading);
      expect(found?.isDefault).toBe(false);
    }
  });

  it("4. exactly one column is pinned: issuer", () => {
    expect(COVERAGE_COLUMNS.filter((c) => c.pinned).map((c) => c.key)).toEqual(["issuer"]);
  });

  it("8. ids are unique and numeric columns are flagged", () => {
    const ids = COVERAGE_COLUMNS.map((c) => c.key);
    expect(new Set(ids).size).toBe(ids.length);
    for (const id of ["mkt:dm", `fact:${NET}`, `delta:${NET}`, "news"]) {
      expect(column(id)?.numeric).toBe(true);
    }
    for (const id of ["issuer", "rv:bics", "rating"]) expect(column(id)?.numeric).toBe(false);
  });

  // 5. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
  // 6. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
  // 7. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
  // 9. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
  // 10. superseded by R16-45.4 (PC-Q9, lead, 2026-12-02)
});
