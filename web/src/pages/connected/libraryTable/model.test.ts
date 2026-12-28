import { describe, expect, it } from "vitest";
import {
  libraryFilterChoices,
  sortLibraryRows,
  filterLibraryRows,
  NO_LIBRARY_FILTERS,
  type LibraryTableRow,
} from "./model";
import { withSearchText } from "./searchText";

const row = (id: string, over: Partial<LibraryTableRow> = {}): LibraryTableRow => ({
  id,
  issuer: id,
  sectorL1: "Technology",
  sectorL2: null,
  pathway: "Full",
  period: "FY24",
  state: "Delivered",
  asOf: "2025-03-31",
  totalLev: null,
  securedLev: null,
  netLev: null,
  intCover: null,
  rating: null,
  nextEvent: null,
  runs: [],
  ...over,
});
const ids = (rows: LibraryTableRow[]) => rows.map((r) => r.id);

describe("sortLibraryRows extras", () => {
  it("sorts report by asOf, then pathway, then period; descending keeps ties in input order", () => {
    const rows = [
      row("a", { asOf: "2025-06-30" }),
      row("b", { asOf: "2025-03-31", pathway: "Lite" }),
      row("c", { asOf: "2025-03-31", pathway: "Full", period: "FY24" }),
      row("d", { asOf: "2025-03-31", pathway: "Full", period: "FY24" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "report", direction: "ascending" }))).toEqual([
      "c",
      "d",
      "b",
      "a",
    ]);
    expect(ids(sortLibraryRows(rows, { column: "report", direction: "descending" }))).toEqual([
      "a",
      "b",
      "c",
      "d",
    ]);
  });

  it("sorts next event by date with missing last in both directions", () => {
    const rows = [
      row("a", { nextEvent: { date: "2025-09-01", label: "x" } }),
      row("b"),
      row("c", { nextEvent: { date: "2025-01-01", label: "y" } }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "nextEvent", direction: "ascending" }))).toEqual([
      "c",
      "a",
      "b",
    ]);
    expect(ids(sortLibraryRows(rows, { column: "nextEvent", direction: "descending" }))).toEqual([
      "a",
      "c",
      "b",
    ]);
  });

  it("sorts sector L2 text with null last in both directions", () => {
    const rows = [row("a", { sectorL2: "Software" }), row("b"), row("c", { sectorL2: "Hardware" })];
    expect(ids(sortLibraryRows(rows, { column: "sectorL2", direction: "ascending" }))).toEqual([
      "c",
      "a",
      "b",
    ]);
    expect(ids(sortLibraryRows(rows, { column: "sectorL2", direction: "descending" }))).toEqual([
      "a",
      "c",
      "b",
    ]);
  });

  it("ranks SD and RD together and D last on the scale; null sort keeps input order", () => {
    const rows = [
      row("d", { rating: "D" }),
      row("sd", { rating: "SD" }),
      row("rd", { rating: "RD" }),
      row("c", { rating: "C" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "ascending" }))).toEqual([
      "c",
      "sd",
      "rd",
      "d",
    ]);
    expect(ids(sortLibraryRows(rows, null))).toEqual(["d", "sd", "rd", "c"]);
  });

  it("keeps off-scale ratings in collator order when descending", () => {
    const rows = [
      row("n", { rating: "NR" }),
      row("w", { rating: "NA" }),
      row("a", { rating: "AAA" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "descending" }))).toEqual([
      "a",
      "w",
      "n",
    ]);
  });
});

describe("filter and choices extras", () => {
  it("ranks a three-part slash text by its worst recognised part", () => {
    const rows = [
      row("x", { rating: "BB / B / A" }),
      row("y", { rating: "B+" }),
      row("z", { rating: "A" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "ascending" }))).toEqual([
      "z",
      "y",
      "x",
    ]);
  });

  it("ignores empty parts in a slash text", () => {
    const rows = [
      row("e", { rating: "B1 / " }),
      row("f", { rating: "BB+" }),
      row("g", { rating: "B" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "ascending" }))).toEqual([
      "f",
      "e",
      "g",
    ]);
  });

  it("keeps SD, RD and D after C with Moody's grades present", () => {
    const rows = [
      row("d", { rating: "D" }),
      row("sd", { rating: "SD" }),
      row("c", { rating: "C" }),
      row("caa3", { rating: "Caa3 / CCC-" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "ascending" }))).toEqual([
      "caa3",
      "c",
      "sd",
      "d",
    ]);
  });

  it("matches the query against rating and L2, and filters by equality", () => {
    const rows = [row("a", { rating: "BB+", sectorL2: "Software" }), row("b", { rating: "A" })];
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, query: "bb+ soft" }))).toEqual([
      "a",
    ]);
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, rating: "A" }))).toEqual(["b"]);
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, sectorL2: "Software" }))).toEqual([
      "a",
    ]);
  });

  it("lists distinct non-empty choices with Unclassified last", () => {
    const rows = [
      row("a", { sectorL1: "Unclassified", rating: "B", period: "FY24" }),
      row("b", { sectorL1: "Energy", rating: "B", period: "FY23", sectorL2: "Oil" }),
      row("c", { sectorL1: "Energy", rating: null, period: "" }),
    ];
    expect(libraryFilterChoices(rows)).toEqual({
      sectorL1: ["Energy", "Unclassified"],
      sectorL2: ["Oil"],
      pathway: ["Full"],
      rating: ["B"],
      period: ["FY23", "FY24"],
    });
  });
});

describe("selected and latest run discovery", () => {
  const rows = withSearchText(
    [
      row("alder", {
        pathway: "Full assessment",
        period: "Q3 2025",
        asOf: "2025-09-30",
        latestRun: {
          pathway: "Earnings Update",
          period: "FY25",
          asOf: "2025-12-31",
          state: "Delivered",
        },
      }),
      row("birch"),
    ],
    new Map(),
  );

  it.each([
    "earnings",
    "FY25",
    "2025-12-31",
    "31 December 2025",
    "Full assessment",
    "Q3 2025",
    "2025-09-30",
    "30 September 2025",
  ])("finds the issuer using %s from either run", (query) => {
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, query }))).toEqual(["alder"]);
  });

  it.each(["FY25", "Q3 2025"])("filters on period %s from either run", (period) => {
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, period }))).toEqual(["alder"]);
  });

  it.each(["Earnings Update", "Full assessment"])("filters on pathway %s", (pathway) => {
    expect(ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, pathway }))).toEqual(["alder"]);
  });

  it("offers pathway and period choices from both runs", () => {
    const { pathway, period } = libraryFilterChoices(rows);
    expect(pathway).toEqual(["Earnings Update", "Full", "Full assessment"]);
    expect(period).toEqual(["FY24", "FY25", "Q3 2025"]);
  });

  it("keeps search and filters working for a row without a separate latest run", () => {
    const filters = {
      ...NO_LIBRARY_FILTERS,
      query: "31 March 2025",
      pathway: "Full",
      period: "FY24",
    };
    expect(ids(filterLibraryRows(rows, filters))).toEqual(["birch"]);
  });

  it("scopes pathway, period and query words per run (B01-F03)", () => {
    const runWith = (over: Partial<typeof NO_LIBRARY_FILTERS>) =>
      ids(filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, ...over }));
    expect(runWith({ pathway: "Full assessment", period: "FY25" })).toEqual([]);
    expect(runWith({ pathway: "Earnings Update", period: "Q3 2025" })).toEqual([]);
    expect(runWith({ pathway: "Full assessment", period: "Q3 2025" })).toEqual(["alder"]);
    expect(runWith({ query: "full fy25" })).toEqual([]);
    expect(runWith({ query: "full 2025-12-31" })).toEqual([]);
    expect(runWith({ query: "alder earnings fy25" })).toEqual(["alder"]);
    expect(runWith({ query: "alder full q3" })).toEqual(["alder"]);
  });
});
