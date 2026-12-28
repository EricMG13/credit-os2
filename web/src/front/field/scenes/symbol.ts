// The company symbol as 17,000 dots on the grid the page draws on: one dot to a cell, a cell being
// 1/150 of the window's height. A dot is (x, y, light, phase) in CSS pixels; a phase below zero stands still,
// so a band dot's phase is x over the side, one line across the symbol's left edge, never below zero.
// The three bands of the symbol are lit; faint currents of the same bands run on to both edges of the window.
import { hash } from "../hash";

export const DOT_COUNT = 17_000;
const ROWS = 150;
const AMBIENT_LIGHT = 0.05;
const CURRENT_LIGHT = 0.16;
const SYMBOL_LIGHT = 0.95;
export const HALF_BAND = 0.0695;

export const ease = (value: number) => {
  const v = Math.min(Math.max(value, 0), 1);
  return v * v * (3 - 2 * v);
};
// Each band's height across the symbol's box, 0 at the top, 1 at the bottom.
type Band = (along: number) => number;
export const BANDS: readonly [Band, Band, Band] = [
  (f) => 0.289 - 0.219 * ease(f),
  () => 0.498,
  (f) => 0.927 - 0.22 * ease(f),
];

/** The symbol's square: left 0.2 of the width, top 0.27 of the height, a side of 0.42 of the height, kept clear of the form's column. */
export function symbolBox(width: number, height: number) {
  return { left: width * 0.2, top: height * 0.27, side: Math.min(height * 0.42, width * 0.34) };
}

// Four independent streams of numbers in [0, 1) from the integer hash.
export const noise = (index: number, stream: number) => hash(index * 4 + stream);

export function symbolDots(width: number, height: number): Float32Array {
  // A window with no area has no grid to draw on: no dots, rather than NaN positions or a loop that never ends.
  if (!(width > 0) || !(height > 0)) return new Float32Array(0);
  const cell = height / ROWS;
  const found = new Map<number, [number, number, number, number]>();
  // Put a dot in the cell holding (x, y); the brighter dot wins a cell.
  const put = (x: number, y: number, light: number, phase: number) => {
    const column = Math.floor(x / cell);
    const row = Math.floor(y / cell);
    if (row < 0 || row >= ROWS) return;
    const key = column * 1000 + row;
    const old = found.get(key);
    if (!old || old[2] < light)
      found.set(key, [(column + 0.5) * cell, (row + 0.5) * cell, light, phase]);
  };
  const { left, top, side } = symbolBox(width, height);
  const bands = (light: number, from: number, to: number) => {
    for (let x = left + from * side; x < left + to * side; x += cell) {
      const along = (x - left) / side;
      BANDS.forEach((centre, band) => {
        for (let v = -HALF_BAND; v < HALF_BAND; v += cell / side) {
          put(x, top + (centre(along) + v) * side, light, Math.max(0, x / side) + band * 0.21);
        }
      });
    }
  };
  bands(CURRENT_LIGHT, -left / side, (width - left) / side);
  bands(SYMBOL_LIGHT, 0, 1);

  let dots = [...found.values()];
  if (dots.length > DOT_COUNT) dots = dots.filter((_, i) => noise(i, 0) < DOT_COUNT / dots.length);
  // Dots still short of the count rest on a coarse grid, mostly dark, so every figure has the same number.
  for (let i = dots.length; i < DOT_COUNT; i += 1)
    dots.push([
      Math.floor((noise(i, 1) * width) / (4 * cell)) * 4 * cell + cell / 2,
      Math.floor(noise(i, 2) * 37.5) * 4 * cell + cell / 2,
      i % 7 ? 0 : AMBIENT_LIGHT,
      -1,
    ]);
  const out = new Float32Array(DOT_COUNT * 4);
  dots.slice(0, DOT_COUNT).forEach((dot, i) => {
    out.set(dot, i * 4);
  });
  return out;
}
