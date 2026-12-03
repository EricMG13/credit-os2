import { layoutRows, rowUnits } from "./layoutRows";

describe("layoutRows", () => {
  it("rounds a fractional height up and treats negatives as one row", () => {
    expect(rowUnits(32.5)).toBe(2);
    expect(rowUnits(-5)).toBe(1);
  });
  it("leaves a grid taller than the panel sum alone, and excludes strip from the sum", () => {
    expect(layoutRows({ strip: 900, grid: 400, scatter: 100 }, null)).toEqual({
      strip: 20,
      grid: 9,
      scatter: 3,
    });
  });
});
