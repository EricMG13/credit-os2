// S6-B0 K4a: row units and rows per card (plan §3.8, §6 K4a). Row unit 32 px, gap 16 px: theme.css:367-369,
// pinned by theme.contract.test.ts:289-290; a card of n rows is 48n - 16 px. Expected values are worked by hand.
import { gridReserve, layoutRows, rowUnits } from "./layoutRows";
import type { CardId } from "./layoutRows";

describe("layoutRows answer key", () => {
  it("1. rowUnits is the smallest n >= 1 with 48n - 16 >= height", () => {
    const cases: [number, number][] = [
      [0, 1],
      [32, 1],
      [33, 2],
      [80, 2], // 2 rows = 80 px
      [81, 3],
      [400, 9], // 9 rows = 416 >= 400 > 368
      [1200, 26], // 26 rows = 1232 >= 1200 > 1184
    ];
    for (const [height, rows] of cases) expect(rowUnits(height), String(height)).toBe(rows);
  });

  // E-CV-15 re-key (coordinator ruling D186): the grid keeps its own rows; the rows the side stack needs
  // beyond it come back from gridReserve, drawn as an empty spacer, never as card height.
  it("2. the grid keeps its own rows; the reserve is the panels' rows beyond them", () => {
    const rows = layoutRows({ strip: 100, grid: 400, scatter: 300, issuer: 280, trend: 200 });
    expect(rows).toEqual({ strip: 3, grid: 9, scatter: 7, issuer: 7, trend: 5 });
    expect(gridReserve(rows, null)).toBe(10); // 7 + 7 + 5 = 19 panel rows, less the grid's 9
  });

  it("3. an expanded panel is left out of the reserve", () => {
    const rows = layoutRows({ strip: 100, grid: 400, scatter: 300, issuer: 280, trend: 200 });
    expect(gridReserve(rows, "scatter")).toBe(3); // 7 + 5 = 12, less 9
  });

  it("4. a tall grid keeps its own rows; an undrawn card gets no key", () => {
    const rows = layoutRows({ strip: 100, grid: 1200, scatter: 300, trend: 200 });
    expect(rows).toEqual({ strip: 3, grid: 26, scatter: 7, trend: 5 });
    expect(gridReserve(rows, null)).toBe(0);
    for (const absent of ["issuer", "sectorAverages", "indexStatistics"]) {
      expect(Object.hasOwn(rows, absent), absent).toBe(false);
    }
  });

  it("5. with no grid drawn, panels keep their own rows", () => {
    const rows = layoutRows({ strip: 100, scatter: 300 });
    expect(rows).toEqual({ strip: 3, scatter: 7 });
    expect(Object.hasOwn(rows, "grid")).toBe(false);
  });

  it("6. does not mutate its input (a frozen input passes)", () => {
    const heights: Partial<Record<CardId, number>> = Object.freeze({
      strip: 100,
      grid: 400,
      scatter: 300,
    });
    expect(() => layoutRows(heights)).not.toThrow();
    expect(heights).toEqual({ strip: 100, grid: 400, scatter: 300 });
  });
});
