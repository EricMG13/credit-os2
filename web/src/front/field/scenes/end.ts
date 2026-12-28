import { grid, type Dims } from "./grid";
import { BANDS, HALF_BAND } from "./symbol";

/** The closing symbol uses the three company bands within its square. */
export function endDots(d: Dims): Float32Array {
  const g = grid(d);
  const [left, top] = [d.width * 0.6, d.height * 0.24];
  const side = Math.min(d.height * 0.52, d.width * 0.32);
  for (let x = left; x < left + side; x += d.cell) {
    const f = (x - left) / side;
    BANDS.forEach((band, i) => {
      for (let v = -HALF_BAND; v < HALF_BAND; v += d.cell / side)
        g.put(x, top + (band(f) + v) * side, 0.8, f + i * 0.21);
    });
  }
  return g.done(0.05);
}
