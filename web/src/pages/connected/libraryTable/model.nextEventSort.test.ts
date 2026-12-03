import { describe, expect, it } from "vitest";
import { groupLibraryRows, sortLibraryRows, type LibraryTableRow } from "./model";

const row = (id: string, nextEvent: LibraryTableRow["nextEvent"], l1 = "X"): LibraryTableRow => ({
  id,
  issuer: id,
  sectorL1: l1,
  sectorL2: null,
  pathway: "p",
  period: "FY",
  state: "Delivered",
  asOf: "2026-06-30",
  totalLev: null,
  securedLev: null,
  netLev: null,
  intCover: null,
  rating: null,
  nextEvent,
  runs: [],
});

const at = (date: string, from: string) => ({ date, label: "e", from: Date.parse(from) });
const ids = (rows: readonly LibraryTableRow[]) => rows.map((r) => r.id);

describe("Next event sort over Calendar precisions", () => {
  const rows = [
    row("day", at("2026-12-01", "2026-12-01")),
    row("quarter", at("2026-Q3", "2026-07-01")),
    row("month", at("2026-11", "2026-11-01")),
    row("year", at("2026", "2026-01-01")),
    row("none", null),
  ];
  it("orders by each event's start, not the written text, missing last", () => {
    expect(ids(sortLibraryRows(rows, { column: "nextEvent", direction: "ascending" }))).toEqual([
      "year",
      "quarter",
      "month",
      "day",
      "none",
    ]);
  });
  it("reverses present events when descending, missing still last", () => {
    expect(ids(sortLibraryRows(rows, { column: "nextEvent", direction: "descending" }))).toEqual([
      "day",
      "month",
      "quarter",
      "year",
      "none",
    ]);
  });
});

describe("Sector L1 sort", () => {
  const rows = [
    row("a", null, "Energy"),
    row("u", null, "Unclassified"),
    row("b", null, "Utilities"),
  ];
  const order = (direction: "ascending" | "descending") =>
    groupLibraryRows(sortLibraryRows(rows, { column: "sectorL1", direction }), direction).map(
      (g) => g.l1,
    );
  it("ascending runs A to Z, Unclassified last", () => {
    expect(order("ascending")).toEqual(["Energy", "Utilities", "Unclassified"]);
  });
  it("descending runs Z to A, Unclassified still last", () => {
    expect(order("descending")).toEqual(["Utilities", "Energy", "Unclassified"]);
  });
});
