// W4 drawing answer key. The fixture is mock/scenes.js and mock/v2.jsx, with the still
// Runs fill from spec section 10. See Explainer.part2.answerKey.test.tsx for the interface.
import { describe, expect, it, vi } from "vitest";
import { glStateOf, installDoubles, wellFormed } from "./canvasDouble";
import { createDrawing, type Drawing } from "./drawing";
import { dotReads, recordGl, sameReads } from "./glRecorder";
import * as scenes from "./scenes";
import type { Light, SceneName } from "./scenes";
import * as still from "./still";

installDoubles();

const W4_SCENES = ["trace", "coverage", "library", "signal", "runs", "end"] as const;
type KeyScene = SceneName | (typeof W4_SCENES)[number];
interface KeyPicture {
  scene: KeyScene;
  step: number;
}

// Use method signatures so the same key type-checks against W3 and W4. These are
// the real functions: on W3 the new inputs still reach the missing scene cases.
const { sceneDots, sceneLight }: {
  sceneDots(scene: KeyScene, width: number, height: number): Float32Array;
  sceneLight(picture: KeyPicture): Light;
} = scenes;
const { drawStill }: {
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
const FRAME = { seconds: 1, hero: 0, sweep: 0, pointer: [-999, -999] as const };

function* dotsOf(data: Float32Array) {
  for (let i = 0; i < data.length; i += 4) {
    const [x, y, light, phase] = [data[i], data[i + 1], data[i + 2], data[i + 3]];
    if (x === undefined || y === undefined || light === undefined || phase === undefined)
      throw new Error("Incomplete dot");
    yield { x, y, light, phase };
  }
}

describe.each([
  [WIDTH, HEIGHT],
  [1024, 768],
])("W4 figures at %i × %i", (width, height) => {
  it.each(W4_SCENES)("%s is a deterministic array of 17,000 finite, visibly lit dots", (scene) => {
    const dots = sceneDots(scene, width, height);
    expect(dots).toBeInstanceOf(Float32Array);
    expect(dots).toHaveLength(POINTS * 4);
    expect(dots.every(Number.isFinite)).toBe(true);
    // The mock's ambient pad is at most 0.05. It cannot stand in for the figure.
    expect([...dotsOf(dots)].some(({ light }) => light >= 0.14)).toBe(true);
    expect(sceneDots(scene, width, height)).toEqual(dots);
  });

  it("each W4 scene puts dots in different positions from every other scene tested", () => {
    const seen = new Map<string, Set<string>>();
    for (const scene of ["symbol", ...W4_SCENES] as const) {
      const dots = sceneDots(scene, width, height);
      const lit = new Set(
        [...dotsOf(dots)]
          .filter(({ light }) => light >= 0.14)
          .map(({ x, y }) => `${String(x)},${String(y)}`),
      );
      for (const [other, prior] of seen)
        expect(lit, `${scene} and ${other} share a layout`).not.toEqual(prior);
      seen.set(scene, lit);
    }
  });

  it("bounds the closing symbol to its mock square without continuing currents", () => {
    const cell = height / 150;
    const left = width * 0.6;
    const top = height * 0.24;
    const side = Math.min(height * 0.52, width * 0.32);
    const lit = [...dotsOf(sceneDots("end", width, height))].filter(({ light }) => light >= 0.1);
    const xs = lit.map(({ x }) => x);
    const ys = lit.map(({ y }) => y);
    // Grid centres can shift each edge by a cell. The outer bands reach the top and bottom.
    for (const [actual, expected] of [
      [Math.min(...xs), left],
      [Math.max(...xs), left + side],
      [Math.min(...ys), top],
      [Math.max(...ys), top + side],
    ] as const) {
      expect(Math.abs(actual - expected)).toBeLessThanOrEqual(2 * cell);
    }
  });
});

it("trace has the left-hand glyph with blank pixels and with no 2D context", () => {
  // canvasDouble supplies all-zero getImageData pixels. Bounds come from traceGeo in the mock.
  const blankPixels = sceneDots("trace", WIDTH, HEIGHT);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  const withoutContext = sceneDots("trace", WIDTH, HEIGHT);
  expect(withoutContext).toEqual(blankPixels);

  const margin = (WIDTH - 1320) / 2;
  const fontSize = Math.min(HEIGHT * 0.3, (WIDTH - 2 * margin) * 0.185);
  const centre = HEIGHT * 0.6;
  const glyph = [...dotsOf(withoutContext)].filter(
    ({ x, light }) => x >= margin - HEIGHT / 150 && x < margin + fontSize * 2.1 && light >= 0.7,
  );
  // The connector crosses the centre. The glyph must also have lit area above and below it.
  expect(glyph.filter(({ y }) => y < centre - fontSize * 0.12).length).toBeGreaterThan(25);
  expect(glyph.filter(({ y }) => y > centre + fontSize * 0.12).length).toBeGreaterThan(25);
});

it("grows the trace head across three steps and clamps it at the endpoints", () => {
  for (const [step, progress] of [
    [-1, 0],
    [0, 0],
    [1, 0.5],
    [2, 1],
    [3, 1],
  ] as const) {
    expect(sceneLight({ scene: "trace", step })).toEqual([0.28 + progress * 0.75, 1.5, 0.3, 0.7]);
  }
});

it.each([
  ["coverage", [2, 1, 0.22, 1]],
  ["library", [2, 1, 0.3, 0.8]],
  ["signal", [2, 1.4, 0.4, 1.2]],
  ["end", [2, 1.2, 0.14, 0.7]],
] as const)("%s uses the light tuple from the mock", (scene, light) => {
  expect(sceneLight({ scene, step: 0 })).toEqual(light);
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
    for (const [i, scene] of (["symbol", ...W4_SCENES] as const).entries()) {
      const seconds = 1 + i * 2;
      drawing.setScene(scene);
      drawing.draw({ ...FRAME, seconds });
      state.draws.length = 0;
      drawing.draw({ ...FRAME, seconds: seconds + 1 });
      expect(state.draws.map(({ count }) => count)).toEqual([POINTS]);
      const current = dotReads(log);
      const expected = sceneDots(scene, WIDTH, HEIGHT);
      expect(current.some((data) => sameReads([data], [expected])), scene).toBe(true);
      expect(seen.some((prior) => sameReads(current, prior)), scene).toBe(false);
      seen.push(current);
    }
    expect(wellFormed()).toEqual([0, 0, 0]);
  } finally {
    drawing.dispose();
  }
});

it("Runs fixes the WebGL light head at 0.6 in instant mode and advances it in moving mode", () => {
  for (const instant of [true, false]) {
    const { drawing, state } = recordedDrawing();
    try {
      drawing.setScene("runs", 0, instant);
      const heads = [1, 2, 3].map((seconds) => {
        state.uniforms.length = 0;
        drawing.draw({ ...FRAME, seconds });
        // With the symbol pass off, the two vec4 uniforms are source and destination light.
        const lights = state.uniforms.filter((values) => values.length === 4);
        expect(lights).toHaveLength(2);
        return lights[1]?.[0];
      });
      if (instant) {
        expect(heads).toEqual([STILL_HEAD, STILL_HEAD, STILL_HEAD]);
      } else {
        expect(heads.every(Number.isFinite)).toBe(true);
        expect(heads[1]).toBeGreaterThan(heads[0]);
        expect(heads[2]).toBeGreaterThan(heads[1]);
      }
    } finally {
      drawing.dispose();
    }
  }
});

it("the 2D Runs still draws phases through 0.6 brighter than the phases after it", () => {
  expect(sceneLight({ scene: "runs", step: 0 })[0]).toBe(STILL_HEAD);
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Expected the 2D recording context");
  const energy = new Map<string, number>();
  const keyOf = (x: number, y: number) => `${String(x)},${String(y)}`;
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
  drawStill(canvas, WIDTH, HEIGHT, 1, { scene: "runs", step: 0 });

  const earlier: number[] = [];
  const later: number[] = [];
  for (const { x, y, light, phase } of dotsOf(sceneDots("runs", WIDTH, HEIGHT))) {
    if (phase < 0 || light < 0.14) continue;
    const group = phase <= STILL_HEAD ? earlier : later;
    group.push(energy.get(keyOf(x, y)) ?? 0);
  }
  expect(earlier.length).toBeGreaterThan(0);
  expect(later.length).toBeGreaterThan(0);
  expect(Math.min(...earlier)).toBeGreaterThan(0);
  expect(Math.max(...later)).toBeLessThan(Math.min(...earlier));
});
