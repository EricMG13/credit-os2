// Answer key for plan rows KW2.1, KW2.2 and KW2.4. The hash vectors were worked in Python with masks to 32 bits.
import { describe, expect, it } from "vitest";
import { hash } from "./hash";
import vectors from "./hash-vectors.json";
import { canvasRatio } from "./ratio";
import { symbolDots } from "./scenes/symbol";

describe("KW2.1 the integer hash", () => {
  it.each(vectors)("hash($input) is $result exactly", ({ input, result }) => {
    expect(hash(input)).toBe(result);
  });

  it("always lands in [0, 1)", () => {
    for (let i = 0; i < 1000; i += 1) {
      const value = hash((i * 2654435761) % 4294967296);
      expect(value).toBeGreaterThanOrEqual(0);
      expect(value).toBeLessThan(1);
    }
  });
});

describe("KW2.2 the canvas pixel ratio", () => {
  it.each([
    [1440, 900, 2, 1.757],
    [1280, 720, 2, 2],
    [3840, 2160, 1, 0.694],
    [1280, 720, 3, 2],
    [800, 600, 1, 1],
  ])("%i x %i at device ratio %i gives %f", (width, height, device, expected) => {
    expect(canvasRatio(width, height, device)).toBeCloseTo(expected, 3);
  });

  it("a size of zero gives a finite number, not Infinity or NaN", () => {
    for (const [width, height] of [
      [0, 0],
      [0, 900],
      [1440, 0],
    ] as const) {
      const ratio = canvasRatio(width, height, 2);
      expect(Number.isFinite(ratio)).toBe(true);
      expect(ratio).toBeLessThanOrEqual(2);
    }
  });
});

const COUNT = 17000;
const SIZES = [
  [1440, 900],
  [1024, 640],
] as const;

describe.each(SIZES)("KW2.4 the symbol figure at %i x %i", (width, height) => {
  const dots = symbolDots(width, height);
  const cell = height / 150;

  it("has 17,000 dots of four finite values", () => {
    expect(dots).toBeInstanceOf(Float32Array);
    expect(dots.length).toBe(COUNT * 4);
    expect(dots.every((value) => Number.isFinite(value))).toBe(true);
  });

  it("is the same array for the same size twice", () => {
    expect(symbolDots(width, height)).toEqual(dots);
  });

  it("keeps every dot within the canvas plus one cell", () => {
    for (let i = 0; i < COUNT; i += 1) {
      expect(dots[i * 4]).toBeGreaterThanOrEqual(-cell);
      expect(dots[i * 4]).toBeLessThanOrEqual(width + cell);
      expect(dots[i * 4 + 1]).toBeGreaterThanOrEqual(-cell);
      expect(dots[i * 4 + 1]).toBeLessThanOrEqual(height + cell);
    }
  });

  // The box is the symbol's own: left 0.2 of the width, top 0.27 and side 0.42 of the height.
  // The approved mock lights about 1,700 dots in it, about 560 to a band; see the report.
  const side = 0.42 * height;
  const left = 0.2 * width;
  const top = 0.27 * height;
  const lit: { x: number; y: number }[] = [];
  for (let i = 0; i < COUNT; i += 1) {
    const [x, y, light] = [dots[i * 4] ?? NaN, dots[i * 4 + 1] ?? NaN, dots[i * 4 + 2] ?? NaN];
    if (light > 0.5 && x >= left && x <= left + side && y >= top && y <= top + side)
      lit.push({ x, y });
  }

  it("lights at least 1,500 dots inside the symbol's box", () => {
    expect(lit.length).toBeGreaterThanOrEqual(1500);
  });

  it.each([0.15, 0.5, 0.85])(
    "shows three separate bands across the box at %f of its width",
    (at) => {
      const column = lit
        .filter(({ x }) => Math.abs((x - left) / side - at) <= 0.05)
        .map(({ y }) => y)
        .sort((a, b) => a - b);
      const groups: number[] = [];
      column.forEach((y, i) => {
        if (i === 0 || y - (column[i - 1] ?? y) > 0.05 * side) groups.push(0);
        groups[groups.length - 1] = (groups[groups.length - 1] ?? 0) + 1;
      });
      expect(groups.length).toBe(3);
      for (const size of groups) expect(size).toBeGreaterThanOrEqual(30);
    },
  );
});

describe("KW2.4 the figure depends on the size", () => {
  it("differs between two window sizes", () => {
    expect(symbolDots(1440, 900)).not.toEqual(symbolDots(1024, 640));
  });
});

describe("KW2.4 a window with no area", () => {
  it.each([
    [0, 0],
    [0, 900],
    [1440, 0],
    [-1440, 900],
    [1440, -900],
    [-5, -5],
  ] as const)("%i x %i returns only finite numbers and returns", (width, height) => {
    const dots = symbolDots(width, height);
    expect(dots.every((value) => Number.isFinite(value))).toBe(true);
    expect(dots.length % 4).toBe(0);
  });
});
