// The page's one integer hash: the same sum in TypeScript and in the symbol program's fragment shader
// (programs.ts), so the picture does not depend on what a graphics card does with `fract(sin(x))`.
// An unsigned 32-bit integer in, a number in [0, 1) out.
export function hash(value: number): number {
  let x = value >>> 0;
  x ^= x >>> 16;
  x = Math.imul(x, 0x7feb352d);
  x ^= x >>> 15;
  x = Math.imul(x, 0x846ca68b);
  x ^= x >>> 16;
  return (x >>> 8) / 16777216;
}
