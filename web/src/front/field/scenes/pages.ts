// The pages figure: a field of small pages, each a title line and lines of text, as the mock's `pages`.
import { grid, type Dims } from "./grid";
import { noise } from "./symbol";

export function pagesDots(d: Dims): Float32Array {
  const g = grid(d);
  const { cell: c, width, height } = d;
  const [w, h, gap] = [21 * c, 29 * c, 4 * c];
  const page = (x: number, y: number, n: number) => {
    const strength = 0.28 + 0.5 * noise(n, 0);
    const phase = noise(n, 1);
    for (let row = 2; row < 28; row += 2) {
      // Every fifth line is left blank; the first is a short title.
      if (row !== 2 && row % 10 === 0) continue;
      const length = row === 2 ? 9 : 12 + Math.floor(noise(n * 31 + row, 2) * 8);
      for (let k = 1; k < length; k += 1)
        g.put(x + k * c, y + row * c, row === 2 ? strength * 1.5 : strength, phase + row * 0.006);
    }
  };
  let n = 0;
  for (let column = 0, x = width * 0.52; x < width + w; column += 1, x += w + gap) {
    // Every other column sits 9 cells higher.
    const top = height * 0.5 - 2.5 * (h + gap) - (column % 2) * 9 * c;
    for (let y = top; y < height + h; y += h + gap) {
      page(x, y, n);
      n += 1;
    }
  }
  return g.done(0.03);
}
