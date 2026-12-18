// W4 drawing answer key. The fixture is mock/scenes.js and mock/v2.jsx, with the still
// Runs fill from spec section 10. See Explainer.part2.answerKey.test.tsx for the interface.
import { describe, expect, it, vi } from "vitest";
import { glStateOf, installDoubles, wellFormed } from "./canvasDouble";
import { createDrawing, type Drawing } from "./drawing";
import { dotReads, recordGl, sameReads } from "./glRecorder";
import * as scenes from "./scenes";
import type { Light, SceneName } from "./scenes";
import { dims } from "./scenes/grid";
import { traceGeo } from "./scenes/trace";
import * as still from "./still";

installDoubles();

const W3_SCENES = ["symbol", "pages", "flow", "lanes"] as const;
const W4_SCENES = ["trace", "coverage", "library", "signal", "runs", "end"] as const;
type W4Scene = (typeof W4_SCENES)[number];
type KeyScene = SceneName | W4Scene;
interface KeyPicture {
  scene: KeyScene;
  step: number;
}

// The method signatures preserve the widened picture inputs used by the answer key.
// Call the real functions through their object so nothing is extracted as an unbound method.
const sceneApi: {
  sceneDots(scene: KeyScene, width: number, height: number): Float32Array;
  sceneLight(picture: KeyPicture): Light;
} = scenes;

const stillApi: {
  drawStill(
    canvas: HTMLCanvasElement,
    width: number,
    height: number,
    ratio: number,
    picture: KeyPicture,
  ): void;
} = still;

type KeyDrawing = Omit<Drawing, "setScene"> & {
  setScene(scene: KeyScene, step?: number, instant?: boolean): void;
};

const WIDTH = 1440;
const HEIGHT = 900;
const POINTS = 17_000;
const STILL_HEAD = 0.6;
const stage = (width: number, height: number) => ({
  cell: height / 150,
  left: width * 0.47,
  top: height * 0.2,
  width: width * 0.53 - Math.max(40, (width - 1320) / 2),
  height: height * 0.62,
});
const FRAME = { seconds: 1, hero: 0, sweep: 0, pointer: [-999, -999] as const };

interface Dot {
  x: number;
  y: number;
  light: number;
  phase: number;
}

function* dotsOf(data: Float32Array): Generator<Dot> {
  for (let i = 0; i < data.length; i += 4) {
    const [x, y, light, phase] = [data[i], data[i + 1], data[i + 2], data[i + 3]];
    if (x === undefined || y === undefined || light === undefined || phase === undefined)
      throw new Error("Incomplete dot");
    yield { x, y, light, phase };
  }
}

const litDots = (data: Float32Array) => [...dotsOf(data)].filter(({ light }) => light >= 0.14);
const keyOf = (x: number, y: number) => `${String(x)},${String(y)}`;
const positions = (dots: Dot[]) => new Set(dots.map(({ x, y }) => keyOf(x, y)));

function expectNear(dots: Dot[], x: number, y: number, radius: number, min: number) {
  expect(
    dots.filter((dot) => Math.hypot(dot.x - x, dot.y - y) <= radius).length,
    `lit dots near (${String(x)}, ${String(y)})`,
  ).toBeGreaterThanOrEqual(min);
}

function expectTrace(dots: Dot[], width: number, height: number) {
  // traceGeo in the mock puts the ratio and filing on opposite sides of the calculation.
  const cell = height / 150;
  const margin = Math.max(40, (width - 1320) / 2);
  const fontSize = Math.min(height * 0.3, (width - 2 * margin) * 0.185);
  const centre = height * 0.6;
  const glyph = dots.filter(
    ({ x, light }) => x >= margin - cell && x < margin + fontSize * 2.1 && light >= 0.7,
  );
  expect(glyph.filter(({ y }) => y < centre - fontSize * 0.12).length).toBeGreaterThan(25);
  expect(glyph.filter(({ y }) => y > centre + fontSize * 0.12).length).toBeGreaterThan(25);
  const pageRight = width - margin;
  for (const y of [centre - 27 * cell, centre + 27 * cell])
    expectNear(dots, pageRight, y, 3 * cell, 3);
  const calculation = margin + (width - 2 * margin) * 0.47;
  expectNear(dots, calculation - 18, centre + 2 * 38, 4 * cell, 3);
}

function expectCoverage(dots: Dot[], box: ReturnType<typeof stage>) {
  const { left, top, width, height, cell } = box;
  expectNear(dots, left, top + height / 2, 3 * cell, 3);
  expectNear(dots, left + width / 2, top + height, 3 * cell, 3);
  // A rising fitted line and three of the eleven mock issuers, including the highlight.
  const fit = dots.filter(({ light, phase }) => Math.abs(light - 0.5) < 0.02 && phase < 0);
  for (const x of [0.12, 0.45, 0.65])
    expectNear(fit, left + x * width, top + (0.94 - x * 0.76) * height, 3 * cell, 1);
  const bubbles = dots.filter(({ light }) => light >= 0.7);
  const sample = (dots: Dot[], x: number, y: number) => {
    expectNear(dots, left + x * width, top + (1 - y) * height, 3 * cell, 12);
  };
  sample(bubbles, 0.17, 0.22);
  sample(bubbles, 0.82, 0.78);
  sample(
    bubbles.filter(({ light }) => light > 1),
    0.64,
    0.63,
  );
}

function expectLibrary(dots: Dot[], box: ReturnType<typeof stage>) {
  const { left, top, width, height, cell } = box;
  const row = height / 7;
  for (let i = 0; i < 7; i += 1) {
    const y = top + (i + 0.3) * row + 2 * cell;
    const local = dots.filter((dot) => Math.abs(dot.y - y) <= 3 * cell);
    expect(local.length, `issuer row ${String(i + 1)}`).toBeGreaterThan(65);
    expect(local.every(({ light }) => (i < 2 ? light > 1 : light < 0.5))).toBe(true);
    for (const x of [left + 105, left + width - 110]) expectNear(local, x, y, 4 * cell, 4);
  }
  expect(dots.filter(({ y }) => Math.abs(y - (top + 0.85 * row)) < cell)).toHaveLength(0);
}

function expectSignal(dots: Dot[], box: ReturnType<typeof stage>) {
  const { left, top, width, height, cell } = box;
  const cx = left + width / 2;
  const cy = top + height / 2;
  const radius = 0.36 * height;
  expect(dots.filter(({ x, y }) => Math.hypot(x - cx, y - cy) < 0.25 * radius)).toHaveLength(0);
  const reach = radius * 0.65;
  for (const direction of [-1, 1]) {
    expectNear(dots, cx + direction * reach, cy, 3 * cell, 12);
    expectNear(dots, cx, cy + direction * reach, 3 * cell, 12);
  }
  const sources = dots.filter(({ light }) => light > 1);
  const landmarks = [
    [0.04, 0.12],
    [0.02, 0.52],
    [0.1, 0.92],
    [0.94, 0.1],
    [0.98, 0.56],
    [0.88, 0.94],
  ] as const;
  for (const [x, y] of landmarks)
    expectNear(sources, left + x * width, top + y * height, 3 * cell, 8);
}

function expectRuns(dots: Dot[], box: ReturnType<typeof stage>) {
  const { left, top, width, height, cell } = box;
  for (let i = 0; i < 16; i += 1) {
    const x = left + ((i % 4) * width) / 4;
    const y = top + (Math.floor(i / 4) * height) / 4;
    const row = dots.filter((dot) => Math.abs(dot.y - (y + height / 8)) < cell);
    for (const fraction of [0.25, 0.75]) {
      const sample = row.find((dot) => Math.abs(dot.x - (x + (fraction * width) / 4)) < cell);
      if (!sample) throw new Error(`Missing Runs block ${String(i + 1)}`);
      expect(sample.phase).toBeCloseTo((i + fraction) / 16, 2);
    }
    const gutter = x + width / 4 - 2 * cell;
    expect(row.some((dot) => Math.abs(dot.x - gutter) < cell)).toBe(false);
  }
}

function expectEnd(dots: Dot[], width: number, height: number) {
  const cell = height / 150;
  const left = width * 0.6;
  const top = height * 0.24;
  const side = Math.min(height * 0.52, width * 0.32);
  const xs = dots.map(({ x }) => x);
  const ys = dots.map(({ y }) => y);
  // The outer bands reach all four edges. No visible current continues outside the square.
  for (const [actual, expected] of [
    [Math.min(...xs), left],
    [Math.max(...xs), left + side],
    [Math.min(...ys), top],
    [Math.max(...ys), top + side],
  ] as const)
    expect(Math.abs(actual - expected)).toBeLessThanOrEqual(2 * cell);
  const middle = dots.filter(({ x }) => Math.abs(x - (left + side / 2)) < cell);
  for (const y of [0.18, 0.5, 0.82])
    expectNear(middle, left + side / 2, top + y * side, 3 * cell, 3);
  for (const y of [0.34, 0.66])
    expect(middle.filter((dot) => Math.abs(dot.y - (top + y * side)) < cell)).toHaveLength(0);
}

// Conservative floors below the mock grid's counts at both sizes. Ignore ambient light ≤ 0.05.
const FLOORS = {
  trace: [350, 8],
  coverage: [400, 9],
  library: [900, 12],
  signal: [1500, 12],
  runs: [5500, 18],
  end: [1300, 8],
} as const;

function expectMockFigure(data: Float32Array, scene: W4Scene, width: number, height: number) {
  expect(data).toBeInstanceOf(Float32Array);
  expect(data).toHaveLength(POINTS * 4);
  expect(data.every(Number.isFinite)).toBe(true);
  expect(
    [...dotsOf(data)].every(
      ({ x, y, light }) =>
        x >= 0 && x <= width && y >= 0 && y <= height && light >= 0 && light <= 1.51,
    ),
    `${scene}: the dot array fits in the viewport and visible light range`,
  ).toBe(true);
  const lit = litDots(data);
  const [minDots, minCells] = FLOORS[scene];
  expect(positions(lit).size).toBeGreaterThanOrEqual(minDots);
  const cells = new Set(
    lit.map(({ x, y }) => keyOf(Math.floor((8 * x) / width), Math.floor((8 * y) / height))),
  );
  expect(cells.size).toBeGreaterThanOrEqual(minCells);
  const box = stage(width, height);
  if (scene === "trace") expectTrace(lit, width, height);
  else if (scene === "end") expectEnd(lit, width, height);
  else {
    const { left, top, width: w, height: h, cell } = box;
    expect(
      lit.every(
        ({ x, y }) =>
          x >= left - 4 * cell &&
          x <= left + w + 4 * cell &&
          y >= top - 4 * cell &&
          y <= top + h + 4 * cell,
      ),
    ).toBe(true);
    const check = {
      coverage: expectCoverage,
      library: expectLibrary,
      signal: expectSignal,
      runs: expectRuns,
    };
    check[scene](lit, box);
  }
}

describe.each([
  [WIDTH, HEIGHT],
  [1024, 768],
])("W4 figures at %i × %i", (width, height) => {
  it.each(W4_SCENES)("%s is a deterministic set of 17,000 dots with the mock geometry", (scene) => {
    const dots = sceneApi.sceneDots(scene, width, height);
    expectMockFigure(dots, scene, width, height);
    expect(sceneApi.sceneDots(scene, width, height)).toEqual(dots);
  });

  it("each W4 scene has visible positions distinct from every W3 and other W4 scene", () => {
    const prior = new Map<KeyScene, Set<string>>(
      W3_SCENES.map((scene) => [
        scene,
        positions(litDots(sceneApi.sceneDots(scene, width, height))),
      ]),
    );
    for (const scene of W4_SCENES) {
      const lit = positions(litDots(sceneApi.sceneDots(scene, width, height)));
      for (const [other, previous] of prior)
        expect(lit, `${scene} and ${other} share a layout`).not.toEqual(previous);
      prior.set(scene, lit);
    }
  });
});

it("trace has the left-hand glyph with blank pixels and with no 2D context", () => {
  // canvasDouble supplies all-zero getImageData pixels.
  const blankPixels = sceneApi.sceneDots("trace", WIDTH, HEIGHT);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const withoutContext = sceneApi.sceneDots("trace", WIDTH, HEIGHT);
  expect(withoutContext).toEqual(blankPixels);
  expectTrace(litDots(withoutContext), WIDTH, HEIGHT);
});

it.each([1366, 500])("keeps the Trace calculation and filing apart at 1024 × %i", (height) => {
  const width = 1024;
  const cell = height / 150;
  const contentRight = width - 40;
  const { tx, tw, px, pw, ph, y } = traceGeo(dims(width, height));
  const tableRight = tx + tw;

  expect(px - tableRight).toBeGreaterThanOrEqual(cell - 1e-6);
  if (height === 1366) expect(px - tableRight).toBeGreaterThanOrEqual(36);
  expect(px).toBeGreaterThanOrEqual(40);
  expect(pw).toBeGreaterThan(0);
  if (height === 500) expect(pw).toBeGreaterThanOrEqual(160);
  expect(ph).toBeGreaterThan(0);
  expect(px + pw).toBeCloseTo(contentRight, 5);
  expect(y - ph / 2).toBeGreaterThanOrEqual(0);
  expect(y + ph / 2).toBeLessThanOrEqual(height);

  // At the page's middle, the mock's two vertical borders are static with light 0.4.
  const borders = litDots(sceneApi.sceneDots("trace", width, height)).filter(
    (dot) => Math.abs(dot.light - 0.4) < 0.001 && dot.phase < 0 && Math.abs(dot.y - y) <= cell,
  );
  expect(borders.length).toBeGreaterThan(0);
  const xs = borders.map(({ x }) => x);
  expect(Math.min(...xs)).toBeGreaterThan(tableRight);
  expect(Math.abs(Math.max(...xs) - contentRight)).toBeLessThanOrEqual(cell);
});

it("grows the trace head across three steps and clamps it at the endpoints", () => {
  for (const [step, progress] of [
    [-1, 0],
    [0, 0],
    [1, 0.5],
    [2, 1],
    [3, 1],
  ] as const) {
    const light = sceneApi.sceneLight({ scene: "trace", step });
    expect(light).toEqual([0.28 + progress * 0.75, 1.5, 0.3, 0.7]);
  }
});

it.each([
  ["coverage", [2, 1, 0.22, 1]],
  ["library", [2, 1, 0.3, 0.8]],
  ["signal", [2, 1.4, 0.4, 1.2]],
  ["end", [2, 1.2, 0.14, 0.7]],
] as const)("%s uses the light tuple from the mock", (scene, light) => {
  expect(sceneApi.sceneLight({ scene, step: 0 })).toEqual(light);
});

function recordedDrawing() {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const context = canvas.getContext("webgl2");
  if (!context) throw new Error("Expected the WebGL recording context");
  const { gl, log } = recordGl(context);
  const drawing: KeyDrawing | null = createDrawing(gl, WIDTH, HEIGHT);
  if (!drawing) throw new Error("Expected the drawing to initialise");
  return { drawing, log, state: glStateOf(canvas) };
}

it("setScene switches what the point pass reads across every W4 scene", () => {
  const { drawing, log, state } = recordedDrawing();
  const seen: Float32Array[][] = [];
  try {
    for (const [i, scene] of W4_SCENES.entries()) {
      const seconds = 1 + i * 2;
      drawing.setScene(scene, 0, true);
      state.draws.length = 0;
      drawing.draw({ ...FRAME, seconds });
      expect(state.draws.map(({ count }) => count)).toEqual([POINTS]);
      const current = dotReads(log);
      const figures = current.filter((data) => data.length === POINTS * 4);
      expect(figures.length).toBeGreaterThan(0);
      for (const data of figures) expectMockFigure(data, scene, WIDTH, HEIGHT);
      expect(
        seen.some((prior) => sameReads(current, prior)),
        scene,
      ).toBe(false);
      seen.push(current);
    }
    expect(wellFormed()).toEqual([0, 0, 0]);
  } finally {
    drawing.dispose();
  }
});

it("keeps at most ten full WebGL figures live when an active morph is interrupted", () => {
  const { drawing, log, state } = recordedDrawing();
  const fullSize = POINTS * 4 * Float32Array.BYTES_PER_ELEMENT;
  try {
    for (const scene of [...W3_SCENES, ...W4_SCENES]) {
      drawing.setScene(scene, 0, true);
      drawing.draw(FRAME);
    }
    drawing.setScene("pages");
    drawing.draw({ ...FRAME, seconds: 2 });
    drawing.draw({ ...FRAME, seconds: 2.3 });
    const [from, , to] = dotReads(log);

    // Coverage was already drawn, but holds neither endpoint of the active end → pages morph.
    drawing.setScene("coverage");
    drawing.draw({ ...FRAME, seconds: 2.3 });
    const [caught, , target] = dotReads(log);

    // Replay allocations, including numeric sizes. Sub-uploads replace bytes without growing
    // the buffer. Deletion releases storage, and the scalar hash does not count as a figure.
    const bound = new Map<unknown, unknown>();
    const bytes = new Map<unknown, number>();
    let peak = 0;
    for (const [name, [first, second]] of log) {
      if (name === "bindBuffer") bound.set(first, second);
      if (name === "deleteBuffer") bytes.delete(first);
      if (name !== "bufferData") continue;
      const buffer = bound.get(first);
      if (buffer === undefined || buffer === null) continue;
      const size = second instanceof Uint8Array ? second.byteLength : Number(second);
      bytes.set(buffer, size);
      peak = Math.max(peak, [...bytes.values()].filter((size) => size === fullSize).length);
    }
    expect(peak).toBeGreaterThan(0);
    expect(peak).toBeLessThanOrEqual(10);

    if (!from || !to || !caught || !target) throw new Error("Expected the two morphs' point data");
    expect(caught).toHaveLength(POINTS * 4);
    expect(caught.every(Number.isFinite)).toBe(true);
    // The next morph should begin from the moving picture, without snapping to either endpoint.
    const inMotion = caught.filter(
      (value, index) => index % 4 < 2 && value !== from[index] && value !== to[index],
    );
    expect(inMotion.length).toBeGreaterThan(POINTS / 2);
    expectMockFigure(target, "coverage", WIDTH, HEIGHT);
    expect(wellFormed()).toEqual([0, 0, 0]);
  } finally {
    drawing.dispose();
  }
  expect(state.of("buffer").filter((buffer) => !state.deleted.has(buffer))).toEqual([]);
});

it("Runs fixes the WebGL light head at 0.6 in instant mode and advances it in moving mode", () => {
  for (const instant of [true, false]) {
    const { drawing, state } = recordedDrawing();
    try {
      drawing.setScene("runs", 0, instant);
      const headAt = (seconds: number) => {
        state.uniforms.length = 0;
        drawing.draw({ ...FRAME, seconds });
        // With the symbol pass off, the two vec4 uniforms are source and destination light.
        const lights = state.uniforms.filter((values) => values.length === 4);
        expect(lights).toHaveLength(2);
        const head = lights[1]?.[0];
        if (head === undefined || !Number.isFinite(head))
          throw new Error("Missing finite Runs light head");
        return head;
      };
      const [first, second, third] = [headAt(1), headAt(2), headAt(3)];
      if (instant) {
        expect([first, second, third]).toEqual([STILL_HEAD, STILL_HEAD, STILL_HEAD]);
      } else {
        expect(second).toBeGreaterThan(first);
        expect(third).toBeGreaterThan(second);
      }
    } finally {
      drawing.dispose();
    }
  }
});

it("the 2D Runs still draws phases through 0.6 brighter than the phases after it", () => {
  expect(sceneApi.sceneLight({ scene: "runs", step: 0 })[0]).toBe(STILL_HEAD);
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Expected the 2D recording context");
  const energy = new Map<string, number>();
  const path: [number, number, number][] = [];
  let alpha = 1;
  const paint = new Proxy(context, {
    get(target, name, receiver) {
      if (name === "beginPath") {
        return () => {
          path.length = 0;
          target.beginPath();
        };
      }
      if (name === "arc") {
        return (...args: Parameters<CanvasRenderingContext2D["arc"]>) => {
          const [x, y, radius] = args;
          path.push([x, y, radius]);
          target.arc(...args);
        };
      }
      if (name === "fill") {
        return () => {
          for (const [x, y, radius] of path) {
            const key = keyOf(x, y);
            energy.set(key, Math.max(energy.get(key) ?? 0, alpha * radius ** 2));
          }
          target.fill();
        };
      }
      const value: unknown = Reflect.get(target, name, receiver);
      return value;
    },
    set(target, name, value: unknown, receiver) {
      if (name === "globalAlpha" && typeof value === "number") alpha = value;
      return Reflect.set(target, name, value, receiver);
    },
  });
  vi.spyOn(canvas, "getContext").mockImplementation(() => paint);
  stillApi.drawStill(canvas, WIDTH, HEIGHT, 1, { scene: "runs", step: 0 });

  const { left, top, width, height, cell } = stage(WIDTH, HEIGHT);
  const [w, h] = [width / 4, height / 4];
  const sample = (block: number, column: number) => {
    const x = left + (block % 4) * w + column * cell;
    const y = top + Math.floor(block / 4) * h + Math.floor(h / (2 * cell)) * cell;
    const centre = (value: number) => (Math.floor(value / cell) + 0.5) * cell;
    return energy.get(keyOf(centre(x), centre(y))) ?? 0;
  };
  // The mock fills left to right, one row at a time. At 0.6, 9 blocks and the first
  // 60% of block 10 have filled. The two adjacent columns straddle that boundary.
  const lastLitColumn = Math.floor((0.6 * w) / cell);
  const earlier = Array.from({ length: 9 }, (_, i) => sample(i, 8));
  earlier.push(sample(9, lastLitColumn));
  const later = [
    sample(9, lastLitColumn + 1),
    ...Array.from({ length: 6 }, (_, i) => sample(i + 10, 8)),
  ];
  expect(Math.min(...earlier)).toBeGreaterThan(0);
  expect(Math.max(...later)).toBeLessThan(Math.min(...earlier));
});
