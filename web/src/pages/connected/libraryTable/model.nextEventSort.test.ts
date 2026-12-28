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

describe("REF-007: strict total order on mixed nextEvent rows (with and without from)", () => {
  const strictlyBefore = (
    a: LibraryTableRow,
    b: LibraryTableRow,
    direction: "ascending" | "descending",
  ) =>
    ids(
      sortLibraryRows(
        [
          { ...b, id: "B" },
          { ...a, id: "A" },
        ],
        {
          column: "nextEvent",
          direction,
        },
      ),
    )[0] === "A";

  it("orders finite-from rows ahead of fallback rows without from, transitively across all mixed triples", () => {
    const lateFromEarlyText = row("late-from-early-text", at("2026-01-01", "2026-12-15"));
    const fallbackMid = row("fallback-mid", { date: "2026-06-01", label: "e" });
    const earlyFromLateText = row("early-from-late-text", at("2026-12-01", "2026-11-01"));
    const sample: LibraryTableRow[] = [
      lateFromEarlyText,
      fallbackMid,
      earlyFromLateText,
      row("fallback-early", { date: "2026-02-01", label: "e" }),
      row("nan-from", { date: "2026-03-01", label: "e", from: Number.NaN }),
      row("tie-from-1", at("2026-Q4", "2026-10-01")),
      row("tie-from-2", at("2026-10-01", "2026-10-01")),
      row("none", null),
    ];

    expect(
      ids(
        sortLibraryRows([lateFromEarlyText, fallbackMid, earlyFromLateText], {
          column: "nextEvent",
          direction: "ascending",
        }),
      ),
    ).toEqual(["early-from-late-text", "late-from-early-text", "fallback-mid"]);

    expect(
      ids(
        sortLibraryRows([fallbackMid, earlyFromLateText, lateFromEarlyText], {
          column: "nextEvent",
          direction: "ascending",
        }),
      ),
    ).toEqual(["early-from-late-text", "late-from-early-text", "fallback-mid"]);

    expect(
      ids(
        sortLibraryRows([lateFromEarlyText, fallbackMid, earlyFromLateText], {
          column: "nextEvent",
          direction: "descending",
        }),
      ),
    ).toEqual(["late-from-early-text", "early-from-late-text", "fallback-mid"]);

    for (const direction of ["ascending", "descending"] as const) {
      for (const x of sample) {
        expect(strictlyBefore(x, x, direction)).toBe(false);
        for (const y of sample) {
          const xy = strictlyBefore(x, y, direction);
          const yx = strictlyBefore(y, x, direction);
          // Anti-symmetry of strict order
          expect(xy && yx).toBe(false);
          for (const z of sample) {
            const yz = strictlyBefore(y, z, direction);
            const xz = strictlyBefore(x, z, direction);
            // Transitivity of strict order (<)
            if (xy && yz) expect(xz).toBe(true);
            // Transitivity of incomparability (~, i.e., neither < nor >)
            const eqXY = !xy && !yx;
            const eqYZ = !yz && !strictlyBefore(z, y, direction);
            if (eqXY && eqYZ) {
              expect(xz).toBe(false);
              expect(strictlyBefore(z, x, direction)).toBe(false);
            }
          }
        }
      }
    }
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
