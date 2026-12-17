import { hash } from "../hash";
import { at, grid, type Dims, type Point } from "./grid";
import { ease } from "./symbol";

export function traceGeo({ width, height, margin, cell }: Dims) {
  const w = width - 2 * margin;
  const fs = Math.min(height * 0.3, w * 0.185);
  const tx = margin + w * 0.47;
  const tw = Math.min(320, w * 0.25);
  const room = Math.max(0, width - margin - tx - tw);
  // Leave room for the curved link and keep the filing label on one line.
  const gap = Math.min(Math.max(41, cell), room / 2);
  const filingUnit = Math.min(Math.max(4.8, cell), (room - gap) / 40);
  const pw = 40 * filingUnit;
  return {
    fs,
    numW: fs * 2.1,
    y: height * 0.6,
    tx,
    tw,
    px: width - margin - pw,
    pw,
    ph: 54 * filingUnit,
    filingUnit,
    row: 38,
  };
}

// Strokes of the illustrative ratio in ems, with y relative to the glyph's middle.
// The diagram uses the same grid with or without font or canvas support. The report value is DOM text.
const STROKES: readonly (readonly Point[])[] = [
  [
    [0.52, -0.32],
    [0.13, -0.32],
    [0.09, 0],
    [0.22, -0.04],
    [0.37, -0.04],
    [0.47, 0],
    [0.53, 0.09],
    [0.53, 0.19],
    [0.48, 0.28],
    [0.37, 0.34],
    [0.23, 0.35],
    [0.11, 0.3],
    [0.07, 0.25],
  ],
  [
    [0.67, 0.34],
    [0.69, 0.34],
  ],
  [
    [0.82, -0.17],
    [0.85, -0.25],
    [0.94, -0.32],
    [1.08, -0.34],
    [1.2, -0.3],
    [1.26, -0.23],
    [1.27, -0.13],
    [1.23, -0.04],
    [1.11, 0.07],
    [0.82, 0.32],
    [0.82, 0.35],
    [1.28, 0.35],
  ],
  [
    [1.42, -0.17],
    [1.86, 0.35],
  ],
  [
    [1.86, -0.17],
    [1.42, 0.35],
  ],
];

function glyph(g: ReturnType<typeof grid>, d: Dims, fs: number, y: number) {
  for (const stroke of STROKES) {
    for (let segment = 1; segment < stroke.length; segment += 1) {
      const [ax, ay] = at(stroke, segment - 1);
      const [bx, by] = at(stroke, segment);
      const steps = Math.max(1, Math.ceil((Math.hypot(bx - ax, by - ay) * fs) / d.cell));
      for (let i = 0; i <= steps; i += 1) {
        const along = i / steps;
        const x = (ax + (bx - ax) * along) * fs;
        g.disc(d.margin + x, y + (ay + (by - ay) * along) * fs, fs * 0.049, 1, x / (400 * d.cell));
      }
    }
  }
}

function filing(g: ReturnType<typeof grid>, q: ReturnType<typeof traceGeo>, cell: number) {
  const top = q.y - q.ph / 2;
  const unit = q.filingUnit;
  for (const y of [top, top + q.ph]) g.rect(q.px, y, q.pw + cell, cell, 0.4);
  for (const x of [q.px, q.px + q.pw]) g.rect(x, top, cell, q.ph + cell, 0.4);
  for (let row = 5; row < 50; row += 3) {
    if (row >= 16 && row <= 23) continue;
    const length = row % 9 === 2 ? 16 : 24 + Math.floor(hash(row) * 10);
    g.rect(q.px + 4 * unit, top + row * unit, (length - 4) * unit, cell, 0.3);
  }
  for (const row of [16, 23])
    g.rect(q.px + 2 * unit, top + row * unit, 37 * unit, cell, 1.2, () => 0.88);
}

export function traceDots(d: Dims): Float32Array {
  const g = grid(d);
  const q = traceGeo(d);
  const link = ([x1, y1]: Point, [x2, y2]: Point, a: number, b: number) => {
    g.path(
      (f) => [x1 + (x2 - x1) * f, y1 + (y2 - y1) * ease(f)],
      160,
      2,
      1.1,
      (f) => a + (b - a) * f,
    );
  };
  glyph(g, d, q.fs, q.y);
  link([d.margin + 1.91 * q.fs + 2 * d.cell, q.y], [q.tx - 18, q.y + 2 * q.row], 0.3, 0.5);
  const tableRight = q.tx + q.tw;
  const inset = (q.px - tableRight) / 4;
  link(
    [tableRight + Math.min(14, inset), q.y + q.row],
    [q.px - Math.min(2 * d.cell, inset), q.y - 7.5 * q.filingUnit],
    0.62,
    0.85,
  );
  filing(g, q, d.cell);
  return g.done(0.03);
}
