// The information-flow figure: one run of dots through each stage, its rows as lines, and knots where the
// stages meet, as the mock's `flow`. The labels of the page sit on the same geometry (`flowGeo`).
import { STAGES } from "../../explainer/copy";
import { at, grid, type Dims, type Point } from "./grid";
import { ease } from "./symbol";

/** How many rows each stage lists. */
export const FLOW_COUNTS = STAGES.map(([, rows]) => rows.length);

/** A column to a stage (`cw` wide, its dots `seg` long) and a line to a row, `gap` apart, about `y0`. */
export function flowGeo(d: Dims) {
  const share = d.width < 1200 ? 0.8 : 0.72;
  const cw = (d.width - 2 * d.margin) / (FLOW_COUNTS.length - 1 + share);
  const y0 = d.height * 0.575;
  const gap = Math.min(50, (d.height * 0.43) / 7);
  return {
    cw,
    seg: cw * share,
    y0,
    gap,
    x: (stage: number) => d.margin + stage * cw,
    y: (stage: number, row: number) => y0 + (row - (at(FLOW_COUNTS, stage) - 1) / 2) * gap,
  };
}

export function flowDots(d: Dims): Float32Array {
  const g = grid(d);
  const q = flowGeo(d);
  const mid = (q.cw - q.seg) / 2;
  const phase = (x: number) => ((x - d.margin) / (d.width - 2 * d.margin)) * 0.999;
  // A joining line from `from` to `to` over `mid` of width, eased.
  const link = (x: number, from: number, to: number, thick: number) => {
    const along = (f: number): Point => [x + f * mid, from + (to - from) * ease(f)];
    g.path(along, 80, thick, 0.7, (f) => phase(x + f * mid));
  };
  FLOW_COUNTS.forEach((n, k) => {
    for (let i = 0; i < n; i += 1) {
      const [x, y] = [q.x(k), q.y(k, i)];
      const knot = q.y0 + (i - (n - 1) / 2) * d.cell * 1.1;
      const thick = n === 1 ? 7 : n < 4 ? 3 : 2;
      const join = n === 1 ? 5 : 2;
      g.path(
        (f) => [x + f * q.seg, y],
        90,
        thick,
        0.95,
        (f) => phase(x + f * q.seg),
      );
      if (k < FLOW_COUNTS.length - 1) link(x + q.seg, y, knot, join);
      if (k > 0) link(x - mid, knot, y, join);
    }
  });
  return g.done(0.035);
}
