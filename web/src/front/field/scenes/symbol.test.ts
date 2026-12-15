import { describe, expect, it } from "vitest";
import { symbolDots } from "./symbol";

describe.each([
  [1440, 900],
  [1024, 640],
] as const)("the phase of the band dots at %i x %i", (width, height) => {
  const dots = symbolDots(width, height);
  const bands: { x: number; phase: number }[] = [];
  for (let i = 0; i < dots.length; i += 4)
    if ((dots[i + 2] ?? 0) > 0.1) bands.push({ x: dots[i] ?? 0, phase: dots[i + 3] ?? 0 });
  const side = Math.min(height * 0.42, width * 0.34);

  it("is never below zero, which marks a dot at rest, in the currents on both sides of the symbol", () => {
    expect(bands.length).toBeGreaterThan(3000);
    expect(bands.filter(({ phase }) => phase < 0)).toEqual([]);
  });

  it("runs on in one line across the symbol's left edge: x over the side plus 0, 0.21 or 0.42 for the band", () => {
    // A dot sits at the middle of its cell, so its phase may differ from x over the side by up to one cell.
    const cell = height / 150 / side;
    for (const { x, phase } of bands) {
      const band = Math.round((phase - x / side) / 0.21);
      expect([0, 1, 2]).toContain(band);
      expect(Math.abs(phase - x / side - band * 0.21)).toBeLessThanOrEqual(cell);
    }
  });
});
