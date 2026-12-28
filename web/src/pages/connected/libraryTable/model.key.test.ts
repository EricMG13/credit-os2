import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { compareDecimal, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { fixture300 } from "./fixture300";
import {
  NO_LIBRARY_FILTERS,
  filterLibraryRows,
  groupLibraryRows,
  libraryDisplayRows,
  libraryFilterChoices,
  runsNewestFirst,
  sortLibraryRows,
} from "./model";
import type { FigureCell, LibraryRunEntry, LibrarySortColumn, LibraryTableRow } from "./model";

const pad = (n: number) => String(n).padStart(3, "0");

const issuerIds = (numbers: readonly number[]) => numbers.map((n) => `issuer-${pad(n)}`);

const figure = (value: string): FigureCell => ({
  key: "net_leverage",
  value,
  unit: "x",
  period: "FY24",
});

function handRow(id: string, over: Partial<LibraryTableRow> = {}): LibraryTableRow {
  return {
    id,
    issuer: `Hand ${id}`,
    sectorL1: "Technology",
    sectorL2: null,
    pathway: "Full credit assessment",
    period: "FY24",
    state: "Delivered",
    asOf: "2025-03-31",
    totalLev: null,
    securedLev: null, // O-18 revised 2026-12-02
    netLev: null,
    intCover: null,
    rating: null,
    nextEvent: null,
    runs: [],
    ...over,
  };
}

const ids = (rows: readonly { id: string }[]) => rows.map((r) => r.id);

const netColumn: LibrarySortColumn = "netLev";
const ascendingNet = { column: netColumn, direction: "ascending" } as const;
const descendingNet = { column: netColumn, direction: "descending" } as const;

describe("S5 key 1: library table model", () => {
  it("1: groups the fixture by sector L1 in collator order, Unclassified last", () => {
    const groups = groupLibraryRows(fixture300());
    expect(groups.map((g) => [g.l1, g.count])).toEqual([
      ["Health Care", 90],
      ["Industrials", 60],
      ["Technology", 120],
      ["Unclassified", 30],
    ]);
  });

  it("2: exactly 30 rows lack net leverage and sort last in both directions, in input order", () => {
    const rows = fixture300();
    expect(rows.filter((r) => r.netLev === null)).toHaveLength(30);
    const missing = issuerIds(Array.from({ length: 30 }, (_, i) => (i + 1) * 10));
    expect(ids(sortLibraryRows(rows, ascendingNet).slice(-30))).toEqual(missing);
    expect(ids(sortLibraryRows(rows, descendingNet).slice(-30))).toEqual(missing);
  });

  it("3: ascending and descending net leverage lead with the expected issuers and figures", () => {
    const rows = fixture300();
    const ascending = sortLibraryRows(rows, ascendingNet);
    expect(ids(ascending.slice(0, 6))).toEqual(issuerIds([1, 51, 101, 151, 201, 251]));
    const firstUp = ascending[0];
    if (!firstUp?.netLev) throw new Error("ascending sort lost the first row");
    expect(firstUp.issuer).toBe("Issuer 001");
    expect(displayNumber(firstUp.netLev.value, "x", "table")).toBe("1.10x");

    const descending = sortLibraryRows(rows, descendingNet);
    expect(ids(descending.slice(0, 6))).toEqual(issuerIds([49, 99, 149, 199, 249, 299]));
    const firstDown = descending[0];
    if (!firstDown?.netLev) throw new Error("descending sort lost the first row");
    expect(displayNumber(firstDown.netLev.value, "x", "table")).toBe("5.90x");
  });

  it("4: filters the fixture by sector L1 and by query", () => {
    const rows = fixture300();
    const issuers = (query: string) =>
      filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, query }).map((r) => r.issuer);
    expect(
      filterLibraryRows(rows, { ...NO_LIBRARY_FILTERS, sectorL1: "Health Care" }),
    ).toHaveLength(90);
    expect(issuers("300")).toEqual(["Issuer 300"]);
    expect(issuers("zzz")).toEqual([]);
    expect(issuers("ISSUER 300")).toEqual(["Issuer 300"]);
    expect(issuers("issuer 30")).toEqual(["Issuer 030", "Issuer 130", "Issuer 230", "Issuer 300"]);
    expect(issuers("   ")).toHaveLength(300);
  });

  it("5: a collapsed group hides its issuers but keeps its count", () => {
    const display = libraryDisplayRows(groupLibraryRows(fixture300()), {
      collapsed: new Set(["Technology"]),
      expanded: new Set(),
    });
    expect(display.filter((d) => d.kind === "issuer")).toHaveLength(180);
    expect(display.filter((d) => d.kind === "group")).toHaveLength(4);
    expect(display.filter((d) => d.kind === "runs")).toHaveLength(0);
    const technology = display.find((d) => d.kind === "group" && d.l1 === "Technology");
    if (technology?.kind !== "group") throw new Error("Technology group row missing");
    expect(technology.count).toBe(120);
    expect(technology.collapsed).toBe(true);
    expect(new Set(ids(display)).size).toBe(display.length);
  });

  it("6: an expanded issuer is followed by its runs row", () => {
    const display = libraryDisplayRows(groupLibraryRows(fixture300()), {
      collapsed: new Set(),
      expanded: new Set(["issuer-005"]),
    });
    expect(display).toHaveLength(300 + 4 + 1);
    const at = display.findIndex((d) => d.id === "issuer:issuer-005");
    const issuer = display[at];
    if (issuer?.kind !== "issuer") throw new Error("issuer-005 row missing");
    expect(issuer.expanded).toBe(true);
    const next = display[at + 1];
    if (next?.kind !== "runs") throw new Error("runs row does not follow issuer-005");
    expect(next.id).toBe("runs:issuer-005");
    expect(next.runs).toHaveLength(1);
  });

  it("7: runs list newest first and ties keep input order", () => {
    const run = (id: string, date: string): LibraryRunEntry => ({
      id,
      date,
      pathway: "Full credit assessment",
      period: "FY24",
    });
    const row = handRow("h", {
      runs: [run("a", "2024-12-31"), run("b", "2025-03-31"), run("c", "2025-03-31")],
    });
    expect(ids(runsNewestFirst(row))).toEqual(["b", "c", "a"]);
  });

  it("8: ratings sort on the letter scale, off-scale after it, missing last", () => {
    const rows = [
      handRow("r1", { rating: "B+" }),
      handRow("r2", { rating: "BB-" }),
      handRow("r3", { rating: "AAA" }),
      handRow("r4", { rating: null }),
      handRow("r5", { rating: "CCC" }),
      handRow("r6", { rating: "NR" }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "ascending" }))).toEqual([
      "r3",
      "r2",
      "r1",
      "r5",
      "r6",
      "r4",
    ]);
    expect(ids(sortLibraryRows(rows, { column: "rating", direction: "descending" }))).toEqual([
      "r5",
      "r1",
      "r2",
      "r3",
      "r6",
      "r4",
    ]);
  });

  it("9: an unreadable figure value sorts with the missing rows, last in both directions", () => {
    const rows = [
      handRow("p", { netLev: figure("2.0") }),
      handRow("q", { netLev: figure("n.a.") }),
      handRow("r", { netLev: figure("1.0") }),
      handRow("s", { netLev: null }),
    ];
    expect(ids(sortLibraryRows(rows, ascendingNet))).toEqual(["r", "p", "q", "s"]);
    expect(ids(sortLibraryRows(rows, descendingNet))).toEqual(["p", "r", "q", "s"]);
  });

  describe("10: properties", () => {
    const decimalText = fc
      .tuple(
        fc.boolean(),
        fc.integer({ min: 0, max: 5 }),
        fc.constantFrom(0, 1, 2),
        fc.integer({ min: 0, max: 99 }),
      )
      .map(([negative, whole, places, fraction]) => {
        const digits = String(fraction).padStart(2, "0").slice(0, places);
        const body = places === 0 ? String(whole) : `${String(whole)}.${digits}`;
        return negative ? `-${body}` : body;
      });
    const netValues = fc.array(fc.option(decimalText, { nil: null }), { maxLength: 60 });
    const toRows = (values: readonly (string | null)[]) =>
      values.map((value, i) =>
        handRow(`row-${String(i)}`, { netLev: value === null ? null : figure(value) }),
      );
    const decimalOf = (row: LibraryTableRow) => {
      const parsed = row.netLev ? readDecimal(row.netLev.value) : null;
      if (!parsed) throw new Error("a present row must hold a readable value");
      return parsed;
    };
    const indexOf = (row: { id: string }) => Number(row.id.slice("row-".length));

    for (const sort of [ascendingNet, descendingNet]) {
      it(`sort ${sort.direction}: a stable permutation, present values ordered, missing last`, () => {
        fc.assert(
          fc.property(netValues, (values) => {
            const input = toRows(values);
            const output = sortLibraryRows(input, sort);
            expect(ids(output).sort()).toEqual(ids(input).sort());
            const present = output.filter((r) => r.netLev !== null);
            const missing = output.filter((r) => r.netLev === null);
            expect(output.slice(0, present.length)).toEqual(present);
            expect(output.slice(present.length)).toEqual(missing);
            expect(present).toHaveLength(values.filter((v) => v !== null).length);
            for (let i = 1; i < present.length && i < 1000; i += 1) {
              const before = present[i - 1];
              const after = present[i];
              if (!before || !after) throw new Error("index out of range");
              const order = compareDecimal(decimalOf(before), decimalOf(after));
              if (sort.direction === "ascending") expect(order).toBeLessThanOrEqual(0);
              else expect(order).toBeGreaterThanOrEqual(0);
              if (order === 0) expect(indexOf(before)).toBeLessThan(indexOf(after));
            }
            for (let i = 1; i < missing.length && i < 1000; i += 1) {
              const before = missing[i - 1];
              const after = missing[i];
              if (!before || !after) throw new Error("index out of range");
              expect(indexOf(before)).toBeLessThan(indexOf(after));
            }
          }),
          { numRuns: 200 },
        );
      });
    }

    it("filter: a subsequence of its input, every kept row matches, and it is idempotent", () => {
      const sectors = ["Technology", "Health Care", "Industrials"];
      const names = ["Alpha Corp", "Beta Ltd", "Gamma Alpha", "Delta"];
      const rowArb = fc.record({
        sectorL1: fc.constantFrom(...sectors),
        issuer: fc.constantFrom(...names),
        rating: fc.constantFrom<string | null>("AA", "BB-", null),
      });
      fc.assert(
        fc.property(
          fc.array(rowArb, { maxLength: 60 }),
          fc.option(fc.constantFrom(...sectors), { nil: null }),
          fc.constantFrom("", "  ", "alpha", "ALPHA corp", "tech", "bb-", "a b", "zzz"),
          (parts, sectorL1, query) => {
            const input = parts.map((p, i) => handRow(`row-${String(i)}`, p));
            const filters = { ...NO_LIBRARY_FILTERS, sectorL1, query };
            const output = filterLibraryRows(input, filters);
            const positions = output.map(indexOf);
            for (let i = 1; i < positions.length && i < 1000; i += 1) {
              expect(positions[i - 1]).toBeLessThan(positions[i] ?? -1);
            }
            const words = query.toLowerCase().split(/\s+/).filter(Boolean);
            for (const row of output) {
              if (sectorL1 !== null) expect(row.sectorL1).toBe(sectorL1);
              const haystack = [
                row.issuer,
                row.sectorL1,
                row.sectorL2 ?? "",
                row.pathway,
                row.period,
                row.rating ?? "",
              ].map((f) => f.toLowerCase());
              for (const word of words) {
                expect(haystack.some((f) => f.includes(word))).toBe(true);
              }
            }
            expect(filterLibraryRows(output, filters)).toEqual(output);
          },
        ),
        { numRuns: 200 },
      );
    });
  });

  it("11: filter choices and the empty filter", () => {
    const rows = fixture300();
    const choices = libraryFilterChoices(rows);
    expect(choices.sectorL1).toEqual(["Health Care", "Industrials", "Technology", "Unclassified"]);
    expect(choices.sectorL2).toEqual([]);
    expect(filterLibraryRows(rows, NO_LIBRARY_FILTERS)).toHaveLength(300);
  });

  it("12: sorts by securedLev, missing last both directions", () => {
    // O-18 revised 2026-12-02
    const sec = (value: string): FigureCell => ({
      key: "secured_leverage",
      value,
      unit: "x",
      period: "FY24",
    });
    const rows = [
      handRow("s1", { securedLev: sec("3.5") }),
      handRow("s2", { securedLev: null }),
      handRow("s3", { securedLev: sec("2.0") }),
    ];
    expect(ids(sortLibraryRows(rows, { column: "securedLev", direction: "ascending" }))).toEqual([
      "s3",
      "s1",
      "s2",
    ]);
    expect(ids(sortLibraryRows(rows, { column: "securedLev", direction: "descending" }))).toEqual([
      "s1",
      "s3",
      "s2",
    ]);
  });
});
