// The grid every figure is drawn on, as the mock's `grid`: a cell is 1/150 of the window's height, a cell
// holds one dot, and the figure's dots are put in the order of their x so that one figure morphs into the next
// without crossing the page. A dot is (x, y, light, phase); a phase below zero stands still.
import { DOT_COUNT, noise } from "./symbol";

const ROWS = 150;

export type Point = readonly [x: number, y: number];
type Dot = [x: number, y: number, light: number, phase: number];
type Hole = readonly [x: number, y: number, width: number, height: number];

export interface Dims {
  width: number;
  height: number;
  cell: number;
  /** The page's side margin: the explainer's text column is 1320 wide, centred. */
  margin: number;
}
export const dims = (width: number, height: number): Dims => ({
  width,
  height,
  cell: height / ROWS,
  margin: Math.max(40, (width - 1320) / 2),
});

/** The item at `index`, or a thrown error: a figure never reads past its own list. */
export function at<T>(list: readonly T[], index: number): T {
  const found = list[index];
  if (found === undefined)
    throw new RangeError(`no item ${String(index)} of ${String(list.length)}`);
  return found;
}

export function grid({ width, cell }: Dims) {
  const found = new Map<number, Dot>();
  const holes: Hole[] = [];
  // Put a dot in the cell holding (x, y); the brighter dot wins a cell.
  const put = (x: number, y: number, light: number, phase: number) => {
    const [column, row] = [Math.floor(x / cell), Math.floor(y / cell)];
    if (row < 0 || row >= ROWS) return;
    const key = column * 1000 + row;
    const old = found.get(key);
    if (!old || old[2] < light)
      found.set(key, [(column + 0.5) * cell, (row + 0.5) * cell, light, phase]);
  };
  return {
    put,
    /** A rectangle of dots, with phase set by the dot's x coordinate. */
    rect(
      x: number,
      y: number,
      w: number,
      h: number,
      light: number,
      phase: (x: number) => number = () => -1,
    ) {
      for (let a = x; a < x + w; a += cell) {
        const columnPhase = phase(a);
        for (let b = y; b < y + h; b += cell) put(a, b, light, columnPhase);
      }
    },
    /** A disc centred in the cell containing (x, y). */
    disc(x: number, y: number, radius: number, light: number, phase: number) {
      const cx = (Math.floor(x / cell) + 0.5) * cell;
      const cy = (Math.floor(y / cell) + 0.5) * cell;
      const r = Math.round(radius / cell - 0.5) + 0.5;
      const edge = Math.floor(r);
      for (let a = -edge; a <= edge; a += 1)
        for (let b = -edge; b <= edge; b += 1)
          if (a * a + b * b <= r * r) put(cx + a * cell, cy + b * cell, light, phase);
    },
    /** A line of `thick` cells along `along(f)` for f from 0 to 1, each dot's phase `phase(f)`. */
    path(
      along: (f: number) => Point,
      steps: number,
      thick: number,
      light: number,
      phase: (f: number) => number,
    ) {
      for (let i = 0; i <= steps; i += 1) {
        const [x, y] = along(i / steps);
        for (let k = 0; k < thick; k += 1)
          put(x, y + (k - (thick - 1) / 2) * cell, light, phase(i / steps));
      }
    },
    /** Dots inside this box are left out, to keep a label clear. */
    hole(x: number, y: number, w: number, h: number) {
      holes.push([x, y, w, h]);
    },
    /** The figure as DOT_COUNT dots: thinned or padded with resting dots, then ordered by x. */
    done(ambient: number): Float32Array {
      let dots = [...found.values()].filter(
        ([x, y]) => !holes.some(([a, b, w, h]) => x > a && x < a + w && y > b && y < b + h),
      );
      if (dots.length > DOT_COUNT)
        dots = dots.filter((_, i) => noise(i, 0) < DOT_COUNT / dots.length);
      for (let i = dots.length; i < DOT_COUNT; i += 1)
        dots.push([
          Math.min(width, Math.floor((noise(i, 1) * width) / (4 * cell)) * 4 * cell + cell / 2),
          Math.floor(noise(i, 2) * 37.5) * 4 * cell + cell / 2,
          i % 7 ? 0 : ambient,
          -1,
        ]);
      const ordered = dots
        .slice(0, DOT_COUNT)
        .map((dot, i) => ({ dot, key: dot[0] + (noise(i, 3) - 0.5) * width * 0.12 }))
        .sort((a, b) => a.key - b.key);
      const out = new Float32Array(DOT_COUNT * 4);
      ordered.forEach(({ dot }, i) => {
        out.set(dot, i * 4);
      });
      return out;
    },
  };
}
