import { grid, type Dims, type Point } from "./grid";
import { ease } from "./symbol";

/** The right-hand area shared by all four Parts figures and their labels. */
export function stageGeo({ width, height, margin }: Dims) {
  return { x: width * 0.47, w: width * 0.53 - margin, y: height * 0.2, h: height * 0.62 };
}

// Illustrative issuer locations, in fractions of the plot, and their radii in cells.
const ISSUERS = [
  [0.08, 0.1, 2],
  [0.17, 0.22, 3],
  [0.25, 0.16, 2],
  [0.31, 0.36, 4],
  [0.41, 0.28, 3],
  [0.48, 0.5, 5],
  [0.57, 0.42, 3],
  [0.64, 0.63, 4],
  [0.74, 0.56, 3],
  [0.82, 0.78, 5],
  [0.92, 0.7, 3],
] as const;

export function coverageDots(d: Dims): Float32Array {
  const g = grid(d);
  const { x, y, w, h } = stageGeo(d);
  g.rect(x, y, d.cell, h, 0.45);
  g.rect(x, y + h, w, d.cell, 0.45);
  for (let f = 0.03; f < 0.98; f += (3 * d.cell) / w)
    g.put(x + f * w, y + h * (0.94 - f * 0.76), 0.5, -1);
  ISSUERS.forEach(([u, v, r], i) => {
    g.disc(x + u * w, y + (1 - v) * h, r * d.cell * 1.25, i === 7 ? 1.5 : 0.8, i * 0.09);
  });
  return g.done(0.03);
}

export function libraryDots(d: Dims): Float32Array {
  const g = grid(d);
  const { x, y, w, h } = stageGeo(d);
  const row = h / 7;
  for (let i = 0; i < 7; i += 1) {
    const top = y + (i + 0.3) * row;
    if (i < 2) g.rect(x + 92, top, w - 190, 5 * d.cell, 1.1, (a) => (a - x) / w + i * 0.1);
    else g.rect(x + 92, top + 1.5 * d.cell, w - 190, 2 * d.cell, 0.4);
  }
  return g.done(0.03);
}

/** Coordinates for Filings, Ratings, Research, News, Regulators and Markets, in that order. */
export const SIGNAL_SOURCES: readonly Point[] = [
  [0.04, 0.12],
  [0.02, 0.52],
  [0.1, 0.92],
  [0.94, 0.1],
  [0.98, 0.56],
  [0.88, 0.94],
];

export function signalDots(d: Dims): Float32Array {
  const g = grid(d);
  const { x, y, w, h } = stageGeo(d);
  const [cx, cy, radius] = [x + w / 2, y + h / 2, h * 0.36];
  for (let a = cx - radius; a < cx + radius; a += d.cell)
    for (let b = cy - radius; b < cy + radius; b += d.cell) {
      const r = Math.hypot(a - cx, b - cy) / radius;
      if (r < 1 && r > 0.3) g.put(a, b, 0.75 * (1 - r) + 0.22, 1 - r * 0.9);
    }
  SIGNAL_SOURCES.forEach(([u, v], i) => {
    const [a, b] = [x + u * w, y + v * h];
    g.disc(a, b, 2.6 * d.cell, 1.1, 0.02 + i * 0.03);
    g.path(
      (f) => [a + (cx - a) * f * 0.62, b + (cy - b) * (ease(f) * 0.5 + f * 0.12)],
      120,
      2,
      0.75,
      (f) => f * 0.3 + i * 0.03,
    );
  });
  return g.done(0.03);
}

export function runsDots(d: Dims): Float32Array {
  const g = grid(d);
  const { x, y, w, h } = stageGeo(d);
  const [cols, rows] = [4, 4];
  const [blockWidth, blockHeight] = [w / cols, h / rows];
  const gutter = 4 * d.cell;
  for (let row = 0; row < rows; row += 1)
    for (let col = 0; col < cols; col += 1) {
      const left = x + col * blockWidth;
      const block = row * cols + col;
      const phase = (a: number) => (block + (a - left) / blockWidth) / (cols * rows);
      g.rect(left, y + row * blockHeight, blockWidth - gutter, blockHeight - gutter, 0.85, phase);
    }
  return g.done(0.02);
}
