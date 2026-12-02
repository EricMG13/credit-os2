import {
  periodsOrdered,
  fieldUnits,
  periodsOf,
  trend,
  type Coverage,
  type CoverageRun,
  type Fact,
  type Issuer,
} from "./coverageData";

const LEVERAGE = "cp-1/leverage/net";
const CONFIDENCE = "cp-2/reader-summary/confidence";
const FINDING = "cp-2/reader-summary/finding";
const MATURITY = "cp-1/debt-maturities/debt-maturing";

function run(key: string, asOf: string, pathwayTitle = "Full credit assessment"): CoverageRun {
  return {
    key,
    folder: `folder ${key}`,
    asOf,
    pathway: "credit_snapshot",
    pathwayTitle,
    cells: { "CP-1": { state: "assessed", gaps: 0 }, "CP-6": { state: "not-assessable" } },
    other: [],
  };
}

function fact(runKey: string, issuer: string, field: string, more: Partial<Fact>): Fact {
  return {
    field,
    issuer,
    run: runKey,
    period: null,
    row: null,
    text: "",
    at: null,
    line: 1,
    output: `${runKey}/CP-1.md`,
    sha256: "a".repeat(64),
    ...more,
  };
}

const data: Coverage = {
  columns: [
    { code: "CP-1", title: "Canonical data foundation" },
    { code: "CP-6", title: "Ic debate challenge" },
  ],
  issuers: [
    {
      key: "alpha",
      name: "Alpha",
      sector: "Aerospace",
      runs: [run("a2", "2026-03-31"), run("a1", "2025-03-31")],
    },
    { key: "beta", name: "Beta", sector: "Retail", runs: [run("b1", "2026-03-31")] },
    {
      key: "gamma",
      name: "Gamma",
      sector: null,
      runs: [run("g1", "2026-06-30", "Lite credit assessment")],
    },
    { key: "delta", name: "Delta", sector: "Retail", runs: [run("d1", "2026-03-31")] },
  ],
  fields: [
    {
      id: LEVERAGE,
      module: "CP-1",
      group: "Leverage",
      label: "Net debt / EBITDA",
      kind: "number",
      series: "period",
    },
    {
      id: CONFIDENCE,
      module: "CP-2",
      group: "Reader summary",
      label: "Confidence",
      kind: "choice",
    },
    { id: FINDING, module: "CP-2", group: "Reader summary", label: "Finding", kind: "text" },
  ],
  facts: [
    fact("a2", "alpha", LEVERAGE, { period: "FY2024", text: "5.1", at: 5.1, unit: "x" }),
    fact("a2", "alpha", LEVERAGE, { period: "FY2025", text: "4.6", at: 4.6, unit: "x" }),
    fact("a1", "alpha", LEVERAGE, { period: "FY2024", text: "5.3", at: 5.3, unit: "x" }),
    fact("b1", "beta", LEVERAGE, { period: "FY2025", text: "0.0", at: 0, unit: "x" }),
    fact("g1", "gamma", LEVERAGE, { period: "FY2025", text: "1,250", at: 1250, unit: "US$m" }),
    fact("d1", "delta", LEVERAGE, {
      period: "FY2025",
      text: "Not supplied: no cash",
      gap: true,
      unit: "x",
    }),
    fact("b1", "beta", MATURITY, { period: "Thereafter", text: "900", at: 900, unit: "US$m" }),
    fact("b1", "beta", MATURITY, { period: "FY2027", text: "40", at: 40, unit: "US$m" }),
    fact("b1", "beta", MATURITY, { period: "FY2026 / 2026-09-30", text: "5", at: 5, unit: "US$m" }),
    fact("a2", "alpha", CONFIDENCE, { text: "High" }),
    fact("b1", "beta", CONFIDENCE, { text: "Low" }),
    fact("a2", "alpha", FINDING, { text: "Covenant headroom is thin.", impact: "Waiver risk" }),
  ],
};

test("periods are read as written and ordered by year", () => {
  expect(periodsOf(data, data.issuers, LEVERAGE)).toEqual(["FY2024", "FY2025"]);
  // "Thereafter" cannot be ordered, so the module's own order stands.
  expect(periodsOf(data, data.issuers, MATURITY)).toEqual([
    "Thereafter",
    "FY2027",
    "FY2026 / 2026-09-30",
  ]);
});

test("a trend follows the module's periods, one line per issuer's newest run, in one unit", () => {
  // B7: the most common unit first (the trend opens on it); "x" is stated by more issuers than "US$m",
  // which the alphabetical order this line held before put first.
  expect(fieldUnits(data, data.issuers, LEVERAGE)).toEqual(["x", "US$m"]);
  const { periods, series } = trend(data, data.issuers, LEVERAGE, "x");
  expect(periods).toEqual(["FY2024", "FY2025"]);
  expect(series.map((s) => [s.name, s.run.key, s.points.map((p) => p?.text ?? null)])).toEqual([
    ["Alpha", "a2", ["5.1", "4.6"]],
    ["Beta", "b1", [null, "0.0"]],
  ]);
});

test("a period of one form is put in time order whatever order the rows are in", () => {
  const dated = (period: string) =>
    fact("b1", "beta", "x", { period, text: "1", at: 1, unit: "x" });
  const mixed: Coverage = {
    ...data,
    facts: [
      dated("FY2025 / 2025-06-30"),
      dated("FY2024 / 2024-12-28"),
      dated("FY2023 / 2023-12-30"),
    ],
  };
  expect(periodsOf(mixed, mixed.issuers, "x")).toEqual([
    "FY2023 / 2023-12-30",
    "FY2024 / 2024-12-28",
    "FY2025 / 2025-06-30",
  ]);
  // A date written in words is read by its month and year.
  const loose: Coverage = { ...data, facts: [dated("30 June 2025"), dated("31 March 2025")] };
  expect(periodsOf(loose, loose.issuers, "x")).toEqual(["31 March 2025", "30 June 2025"]);
  // A label with no year is not placed, so the modules' own order stands.
  const unread: Coverage = { ...data, facts: [dated("Second half"), dated("First half")] };
  expect(periodsOf(unread, unread.issuers, "x")).toEqual(["Second half", "First half"]);
});

test("a period stated twice has no one figure: it is not drawn", () => {
  const twice: Coverage = {
    ...data,
    facts: [
      ...data.facts,
      fact("a2", "alpha", LEVERAGE, { period: "FY2025", text: "4.1", at: 4.1, unit: "x" }),
    ],
  };
  const [series] = trend(twice, twice.issuers, LEVERAGE, "x").series;
  expect(series?.points.map((point) => point?.text ?? null)).toEqual(["5.1", null]);
});

const ltm = (rows: [string, number][]): Coverage => ({
  ...data,
  issuers: [data.issuers[0] as Issuer],
  facts: rows.map(([period, at], line) =>
    fact("a2", "alpha", LEVERAGE, { period, text: String(at), at, unit: "x", line }),
  ),
});

// Owner's ruling, 2026-11-25: fiscal years oldest first, then year to date, last twelve months,
// pro forma and forecast periods; every expected order below is written by hand.
test("a trend puts last twelve months, quarters and forecasts in the one period order", () => {
  const one = (rows: [string, number][]) => trend(ltm(rows), ltm(rows).issuers, LEVERAGE, "x");
  const newestFirst = one([
    ["LTM Jun 2026", 4.0],
    ["LTM Dec 2025", 4.5],
    ["LTM Jun 2025", 5.0],
    ["LTM Dec 2024", 5.5],
  ]);
  expect(newestFirst.ordered).toBe(true);
  expect(newestFirst.periods).toEqual([
    "LTM Dec 2024",
    "LTM Jun 2025",
    "LTM Dec 2025",
    "LTM Jun 2026",
  ]);
  const quarters = one([
    ["Q3 2025", 1],
    ["Q4 2025", 2],
    ["Q1 2025", 3],
  ]);
  expect(quarters.ordered).toBe(true);
  expect(quarters.periods).toEqual(["Q1 2025", "Q3 2025", "Q4 2025"]);
  const mixed = one([
    ["FY2026E", 1],
    ["PF LTM Dec 2025", 5],
    ["LTM Dec 2025", 4],
    ["FY2024", 2],
    ["FY2025", 3],
  ]);
  expect(mixed.ordered).toBe(true);
  expect(mixed.periods).toEqual(["FY2024", "FY2025", "LTM Dec 2025", "PF LTM Dec 2025", "FY2026E"]);
  const fiscal = one([
    ["FY2025", 3],
    ["FY2023", 1],
    ["FY2024", 2],
  ]);
  expect(fiscal.ordered).toBe(true);
  expect(fiscal.periods).toEqual(["FY2023", "FY2024", "FY2025"]);
  expect(
    one([
      ["2025-03-31", 1],
      ["2024-09-30", 2],
    ]).ordered,
  ).toBe(true);
  // A label the rule cannot read leaves the modules' own order, and says so.
  const unread = one([
    ["Second half", 1],
    ["FY2024", 2],
  ]);
  expect(unread.ordered).toBe(false);
  expect(unread.periods).toEqual(["Second half", "FY2024"]);
  // One label is trivially in order, whatever it is.
  expect(one([["Second half", 1]]).ordered).toBe(true);
});

test("periods the rule cannot order are reported as unordered", () => {
  const unordered = ltm([
    ["Second half", 4.0],
    ["First half", 4.5],
  ]);
  expect(periodsOrdered(unordered, unordered.issuers, LEVERAGE)).toBe(false);
  const newestFirst = ltm([
    ["LTM Jun 2026", 4.0],
    ["LTM Dec 2025", 4.5],
  ]);
  expect(periodsOrdered(newestFirst, newestFirst.issuers, LEVERAGE)).toBe(true);
  const ordered = ltm([
    ["FY2024", 4.0],
    ["FY2025", 4.5],
  ]);
  expect(periodsOrdered(ordered, ordered.issuers, LEVERAGE)).toBe(true);
});

it("exports no second NO_FILTERS or Filters: the page's filters are coverage/model's (R16-30)", async () => {
  const exported = Object.keys(await import("./coverageData"));
  expect(exported).not.toContain("NO_FILTERS");
  expect(exported).not.toContain("Filters");
});
