// The lanes figure: three lanes (people, AI models, code) and one line through the eight steps, with a short
// loop back for the repair, as the mock's `lanes`. The labels sit on the same geometry (`laneGeo`).
import { at, grid, type Dims, type Point } from "./grid";
import { BANDS, ease } from "./symbol";

// Where each step sits along the lanes (0 to 1), and in which lane.
const STEP_AT: readonly (readonly [number, number])[] = [
  [0.15, 0],
  [0.262, 2],
  [0.375, 0],
  [0.5, 1],
  [0.625, 2],
  [0.745, 1],
  [0.855, 2],
  [0.95, 0],
];
export const STEP_COUNT = STEP_AT.length;
export const STEP_LANES = STEP_AT.map(([, lane]) => lane);
// The room kept clear round a step's label, and round a lane's name.
const LABEL = [124, 46] as const;
const NAME = [98, 34] as const;

export function laneGeo(d: Dims) {
  const w = d.width - 2 * d.margin;
  const s = d.height * 0.6;
  const y0 = d.height * 0.315;
  const bandY = (lane: number, f: number) => y0 + at(BANDS, lane)(f) * s;
  const points: Point[] = STEP_AT.map(([f, lane]) => [d.margin + f * w, bandY(lane, f)]);
  return { w, s, y0, bandY, p: (step: number) => at(points, step) };
}

export function lanesDots(d: Dims): Float32Array {
  const g = grid(d);
  const q = laneGeo(d);
  for (let x = d.margin; x < d.margin + q.w; x += d.cell) {
    const f = (x - d.margin) / q.w;
    BANDS.forEach((band, lane) => {
      for (let v = -0.062; v < 0.062; v += d.cell / q.s)
        g.put(x, q.y0 + (band(f) + v) * q.s, lane === 1 ? 0.2 : 0.09, -1);
    });
  }
  for (let i = 0; i < STEP_COUNT - 1; i += 1) {
    const [a, b] = q.p(i);
    const [x, y] = q.p(i + 1);
    const along = (f: number): Point => [a + (x - a) * f, b + (y - b) * ease(f)];
    g.path(along, 260, 3, 1.15, (f) => (i + f) / (STEP_COUNT - 1 + 0.02));
  }
  // The repair: from the fifth step back towards the fourth, in a loop.
  const [fromX, fromY] = q.p(4);
  const [toX, toY] = q.p(3);
  const loop = (f: number): Point => [
    fromX + (toX - fromX) * f - Math.sin(f * 3.14) * 46,
    fromY + (toY - fromY) * f + Math.sin(f * 3.14) * 30,
  ];
  g.path(loop, 60, 1, 0.6, () => 0.6);
  for (let i = 0; i < STEP_COUNT; i += 1) {
    const [u, v] = q.p(i);
    g.hole(u - LABEL[0] / 2, v - LABEL[1] / 2, LABEL[0], LABEL[1]);
  }
  for (const lane of [0, 1, 2])
    g.hole(d.margin - 4, q.bandY(lane, 0.03) - NAME[1] / 2, NAME[0], NAME[1]);
  return g.done(0.03);
}
