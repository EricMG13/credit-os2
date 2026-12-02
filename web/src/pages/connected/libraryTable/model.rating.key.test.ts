import { describe, expect, it } from "vitest";
import { fixture300 } from "./fixture300";
import { sortLibraryRows } from "./model";
import type { LibraryTableRow } from "./model";

const first = fixture300()[0];
if (first === undefined) {
  throw new Error("fixture300 has no first row");
}
const base: LibraryTableRow = first;

const makeRow = (id: string, rating: string | null): LibraryTableRow => ({
  ...base,
  id,
  rating,
});

const ids = (rows: readonly { id: string }[]) => rows.map((r) => r.id);

const ascending = { column: "rating", direction: "ascending" } as const;
const descending = { column: "rating", direction: "descending" } as const;

describe("S5 rating key: Moody's and X / Y index ratings", () => {
  it("1: ranks Moody's and slash texts by the worse part, off-scale then missing last", () => {
    const rows = [
      makeRow("r1", "B1 / B"),
      makeRow("r2", "Caa1 / CCC+"),
      makeRow("r3", "Ba3 / BB-"),
      makeRow("r4", "B2"),
      makeRow("r5", "BB+"),
      makeRow("r6", "Aa1"),
      makeRow("r7", null),
      makeRow("r8", "NR"),
      makeRow("r9", "WR / NR"),
    ];
    expect(ids(sortLibraryRows(rows, ascending))).toEqual([
      "r6",
      "r5",
      "r3",
      "r1",
      "r4",
      "r2",
      "r8",
      "r9",
      "r7",
    ]);
    expect(ids(sortLibraryRows(rows, descending))).toEqual([
      "r2",
      "r1",
      "r4",
      "r3",
      "r5",
      "r6",
      "r8",
      "r9",
      "r7",
    ]);
  });

  it("2: equal ranks keep input order, with or without spaces around the slash", () => {
    const first2 = [makeRow("p1", "B1 / NR"), makeRow("p2", "B+")];
    expect(ids(sortLibraryRows(first2, ascending))).toEqual(["p1", "p2"]);
    const second = [makeRow("p3", "B1/B"), makeRow("p4", "B")];
    expect(ids(sortLibraryRows(second, ascending))).toEqual(["p3", "p4"]);
  });

  it("3: Moody's grades alone rank with the letter grades by position", () => {
    const rows = [
      makeRow("m1", "Ca"),
      makeRow("m2", "CC"),
      makeRow("m3", "C"),
      makeRow("m4", "Caa3"),
    ];
    expect(ids(sortLibraryRows(rows, ascending))).toEqual(["m4", "m1", "m2", "m3"]);
  });

  it("4: matching is case-sensitive, so b1 is off-scale", () => {
    const rows = [makeRow("c1", "b1"), makeRow("c2", "B3")];
    expect(ids(sortLibraryRows(rows, ascending))).toEqual(["c2", "c1"]);
  });
});
