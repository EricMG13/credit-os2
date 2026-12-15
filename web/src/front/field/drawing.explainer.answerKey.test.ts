// Answer key for what the explainer asks of the drawing (plan rows KW3.1 to KW3.4, carried W2 findings):
// the symbol pass and the dot pass blend (W2 pre-merge L2, the #768 ruling), the programs are unbound
// before they are deleted (W2F-03), and a scene change swaps the dot data. Interface: see the comment
// block of explainer/Explainer.answerKey.test.tsx. W2F-01, W2F-04 and W2F-05 are browser-proof items.
import { describe, expect, it } from "vitest";
import { glStateOf, installDoubles, wellFormed } from "./canvasDouble";
import { createDrawing } from "./drawing";
import { DOT_COUNT, symbolDots } from "./scenes/symbol";
import { sceneDots, type SceneName } from "./scenes";

installDoubles();

const START = { seconds: 1, sweep: 0, pointer: [-999, -999] as const };
const SCENES: SceneName[] = ["symbol", "pages", "flow", "lanes"];

/** A drawing on a context whose every call is logged, in order, with its arguments. */
function recorded() {
  const canvas = document.createElement("canvas");
  const real = canvas.getContext("webgl2") as WebGL2RenderingContext;
  const log: [string, unknown[]][] = [];
  const gl = new Proxy(real, {
    get(target, name) {
      const value = (target as unknown as Record<string, unknown>)[name as string];
      return typeof value === "function" && typeof name === "string"
        ? (...args: unknown[]) => {
            log.push([name, args]);
            return (value as (...a: unknown[]) => unknown)(...args);
          }
        : value;
    },
  });
  return { gl: real, log, state: glStateOf(canvas), drawing: createDrawing(gl, 1440, 900) };
}
const uniformsOf = (hero: number | undefined) => {
  const { drawing, state } = recorded();
  state.uniforms = [];
  drawing?.draw({ ...START, ...(hero === undefined ? {} : { hero }) });
  return JSON.stringify(state.uniforms);
};

describe("the two passes blend", () => {
  it("has blending on, as premultiplied alpha, when the dot pass is drawn, and never switched off before it", () => {
    const { gl, log, drawing } = recorded();
    drawing?.draw({ ...START, hero: 0.5 });
    const dots = log.findIndex(([n, a]) => n === "drawArrays" && a[0] === gl.POINTS);
    expect(dots).toBeGreaterThan(-1);
    const before = log.slice(0, dots);
    const toggles = before.filter(([n, a]) => /^(enable|disable)$/.test(n) && a[0] === gl.BLEND);
    expect(toggles.at(-1)?.[0]).toBe("enable");
    expect(before.filter(([n]) => n === "blendFunc").at(-1)?.[1]).toEqual([gl.ONE, gl.ONE_MINUS_SRC_ALPHA]);
  });

  it("draws both passes in one frame at every strength of the symbol, so the dots show through", () => {
    for (const hero of [0, 0.5, 1]) {
      const { state, drawing } = recorded();
      state.draws = [];
      drawing?.draw({ ...START, hero });
      expect(state.draws.map((d) => d.count).sort((a, b) => b - a)[0]).toBe(DOT_COUNT);
      expect(new Set(state.draws.map((d) => d.program)).size).toBe(2);
    }
  });

  it("sends the symbol's strength to the graphics card: hero 0, 0.5 and 1 each give another frame, and a missing one is 1", () => {
    const [none, zero, half, one] = [undefined, 0, 0.5, 1].map(uniformsOf);
    expect(new Set([zero, half, one]).size).toBe(3);
    expect(none).toBe(one);
  });
});

describe("dispose", () => {
  it("unbinds the program (useProgram(null)) before the first program is deleted", () => {
    const { log, drawing, state } = recorded();
    drawing?.draw(START);
    log.length = 0;
    drawing?.dispose();
    const unbind = log.findIndex(([n, a]) => n === "useProgram" && a[0] === null);
    const firstDelete = log.findIndex(([n]) => n === "deleteProgram");
    expect(unbind).toBeGreaterThan(-1);
    expect(firstDelete).toBeGreaterThan(unbind);
    expect(state.current).toBeNull();
    expect(state.of("program").filter((o) => !state.deleted.has(o))).toEqual([]);
  });
});

describe("a scene change", () => {
  it.each(SCENES.slice(1))("setScene(%s) uploads new dots, the next frame is still two draws, and dispose frees all", (scene) => {
    const { state, drawing } = recorded();
    drawing?.draw(START);
    const before = state.uploads.length;
    drawing?.setScene(scene);
    expect(state.uploads.length).toBeGreaterThan(before);
    state.draws = [];
    drawing?.draw(START);
    expect(state.draws).toHaveLength(2);
    expect(wellFormed()).toEqual([0, 0, 0]);
    drawing?.dispose();
    for (const kind of ["program", "buffer", "vertexArray", "texture"])
      expect(state.of(kind).filter((o) => !state.deleted.has(o))).toEqual([]);
  });
});

describe.each([
  [1440, 900],
  [1024, 640],
] as const)("the dots of each scene at %i x %i", (width, height) => {
  it.each(SCENES)("%s: 17,000 dots of x, y, light, phase, all finite and near the window, the same every time", (scene) => {
    const dots = sceneDots(scene, width, height);
    expect(dots).toBeInstanceOf(Float32Array);
    expect(dots).toHaveLength(DOT_COUNT * 4);
    for (let i = 0; i < dots.length; i += 4) {
      const [x, y, light, phase] = [dots[i], dots[i + 1], dots[i + 2], dots[i + 3]] as number[];
      expect([x, y, light, phase].every(Number.isFinite)).toBe(true);
      // A figure may run off the edge by a page's width (the mock's pages do); nothing is far away.
      expect(x).toBeGreaterThanOrEqual(-0.25 * width);
      expect(x).toBeLessThanOrEqual(1.25 * width);
      expect(y).toBeGreaterThanOrEqual(-0.25 * height);
      expect(y).toBeLessThanOrEqual(1.25 * height);
      expect(light).toBeGreaterThanOrEqual(0);
      expect(light).toBeLessThanOrEqual(1.5);
    }
    expect(sceneDots(scene, width, height)).toEqual(dots);
  });

  it("the four scenes are four different pictures, the symbol one being symbolDots", () => {
    const pictures = SCENES.map((scene) => sceneDots(scene, width, height));
    expect(pictures[0]).toEqual(symbolDots(width, height));
    for (let a = 0; a < pictures.length; a += 1)
      for (let b = a + 1; b < pictures.length; b += 1) expect(pictures[a]).not.toEqual(pictures[b]);
  });

  it("a scene brightens a real part of the window: at least 2,000 dots at light 0.3 or more, other than the dots at rest", () => {
    for (const scene of SCENES.slice(1)) {
      const dots = sceneDots(scene, width, height);
      let lit = 0;
      for (let i = 2; i < dots.length; i += 4) if ((dots[i] ?? 0) >= 0.3) lit += 1;
      expect(lit, scene).toBeGreaterThanOrEqual(2000);
    }
  });
});
