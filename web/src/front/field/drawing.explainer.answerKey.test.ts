// Answer key for what the explainer asks of the drawing (plan rows KW3.1 to KW3.4, carried W2 findings):
// the symbol pass and the dot pass blend (W2 pre-merge L2, the PR 768 ruling), the programs are unbound
// before they are deleted (W2F-03), and a scene change swaps what the dot pass reads. Interface: see the
// comment block of explainer/Explainer.answerKey.test.tsx. W2F-01, W2F-04 and W2F-05 are browser-proof
// items. Shared recorder: ./glRecorder.ts (part of the key).
import { describe, expect, it } from "vitest";
import { glStateOf, installDoubles, wellFormed } from "./canvasDouble";
import { createDrawing } from "./drawing";
import { dotReads, recordGl, sameReads, type GlLog } from "./glRecorder";
import { DOT_COUNT, symbolDots } from "./scenes/symbol";
import { sceneDots, type SceneName } from "./scenes";

installDoubles();

const START = { seconds: 1, sweep: 0, pointer: [-999, -999] as const };
const SCENES: SceneName[] = ["symbol", "pages", "flow", "lanes"];

/** A drawing on a context whose every call is logged, in order, with its arguments. */
function recorded() {
  const canvas = document.createElement("canvas");
  const real = canvas.getContext("webgl2") as WebGL2RenderingContext;
  const { gl, log } = recordGl(real);
  return { gl: real, log, state: glStateOf(canvas), drawing: createDrawing(gl, 1440, 900) };
}
const uniformsOf = (hero: number | undefined) => {
  const { drawing, state } = recorded();
  state.uniforms = [];
  drawing?.draw({ ...START, ...(hero === undefined ? {} : { hero }) });
  return JSON.stringify(state.uniforms);
};
/** One frame at `hero`: the whole log (creation included, where blending may be set), with the index of each pass's draw. */
function frameAt(hero: number) {
  const { gl, log, drawing } = recorded();
  drawing?.draw({ ...START, hero });
  const drawn = (mode: number) => log.findIndex(([n, a]) => n === "drawArrays" && a[0] === mode);
  return { gl, log, dots: drawn(gl.POINTS), symbol: drawn(gl.TRIANGLES) };
}
/** The blend state in force just before call `at`; a context starts with blending off and (ONE, ZERO). */
function blendBefore(log: GlLog, at: number, gl: WebGL2RenderingContext) {
  let on = false;
  let func: unknown[] = [gl.ONE, gl.ZERO, gl.ONE, gl.ZERO];
  for (const [name, args] of log.slice(0, at)) {
    if (/^(enable|disable)$/.test(name) && args[0] === gl.BLEND) on = name === "enable";
    if (name === "blendFunc") func = [args[0], args[1], args[0], args[1]];
    if (name === "blendFuncSeparate") func = args;
  }
  return { on, func };
}

describe("the two passes blend", () => {
  it("draws the dots, then the symbol over them, with blending on as premultiplied alpha at both draws", () => {
    // Wrong: gl.disable(gl.BLEND) before the symbol pass, another blend function there, or the symbol first.
    const { gl, log, dots, symbol } = frameAt(0.5);
    expect(dots).toBeGreaterThan(-1);
    expect(symbol).toBeGreaterThan(dots); // the symbol is drawn over the dots
    const premultiplied = [gl.ONE, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA];
    for (const at of [dots, symbol]) {
      const state = blendBefore(log, at, gl);
      expect(state.on, `blend enabled at call ${String(at)}`).toBe(true);
      expect(state.func, `blend function at call ${String(at)}`).toEqual(premultiplied);
    }
  });

  it("the symbol pass answers to hero, so at 0.5 it does not hide the dots as it does at 1", () => {
    // Wrong (origin/main): the symbol pass ignores hero, so it covers the dots whatever the strength.
    const symbolPass = (hero: number) => {
      const { log, dots, symbol } = frameAt(hero);
      expect(dots, `hero ${String(hero)}: the dot pass`).toBeGreaterThan(-1);
      expect(symbol, `hero ${String(hero)}: the symbol pass after it`).toBeGreaterThan(dots);
      return JSON.stringify(log.slice(dots + 1, symbol).filter(([n]) => n.startsWith("uniform")));
    };
    expect(symbolPass(0.5)).not.toBe(symbolPass(1));
    expect(symbolPass(0.25)).not.toBe(symbolPass(0.5));
  });

  it("draws both passes in one frame while the symbol shows (hero above 0), so the dots show through", () => {
    for (const hero of [0.5, 1]) {
      const { state, drawing } = recorded();
      state.draws = [];
      drawing?.draw({ ...START, hero });
      expect(
        state.draws.map((d) => d.count).sort((a, b) => b - a)[0],
        `hero ${String(hero)}`,
      ).toBe(DOT_COUNT);
      expect(new Set(state.draws.map((d) => d.program)).size, `hero ${String(hero)}`).toBe(2);
    }
  });

  it("at hero 0 the dot pass is drawn; the symbol pass may be skipped (spec section 10, Pause)", () => {
    const { state, drawing } = recorded();
    state.draws = [];
    drawing?.draw({ ...START, hero: 0 });
    expect(state.draws.map((d) => d.count)).toContain(DOT_COUNT);
    expect(wellFormed()).toEqual([0, 0, 0]);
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
  // What is drawn decides, not how it got to the card: an upload, bufferSubData or binding another
  // pre-uploaded buffer all pass (glRecorder.dotReads replays them). Wrong: setScene that does nothing.
  it.each(SCENES.slice(1))(
    "setScene(%s): the dot pass reads other positions, the next frame is still two draws, and dispose frees all",
    (scene) => {
      const { log, state, drawing } = recorded();
      drawing?.draw(START);
      const before = dotReads(log);
      expect(before.length).toBeGreaterThan(0); // the dot pass was drawn and read something
      drawing?.setScene(scene);
      state.draws = [];
      drawing?.draw(START);
      expect(sameReads(dotReads(log), before), "the dot pass reads what it read before").toBe(
        false,
      );
      expect(state.draws).toHaveLength(2);
      expect(wellFormed()).toEqual([0, 0, 0]);
      drawing?.dispose();
      for (const kind of ["program", "buffer", "vertexArray", "texture"])
        expect(state.of(kind).filter((o) => !state.deleted.has(o))).toEqual([]);
    },
  );
});

/**
 * Problems with a scene's dots, as a list of sentences (empty when sound). The bounds and floors come from a
 * port of mock/scenes.js worked at 1440x900 and 1024x640: x runs 0.002W to 1.115W, y 0.003H to 0.99H, light
 * 0 to 1.16; lit dots (light >= 0.3) number pages 4141/4076, flow 2606/2672, lanes 468/520 (symbol 1701);
 * they span at least 0.59W x 0.34H and fall in at least 17 of the 64 cells of an 8 x 8 grid. The key is set
 * below those: 300 lit, a span of 0.45W x 0.25H, 10 cells.
 */
function problemsOf(dots: Float32Array, width: number, height: number, picture: boolean) {
  const count = { nonFinite: 0, outside: 0, light: 0 };
  const lit = {
    n: 0,
    x0: Infinity,
    x1: -Infinity,
    y0: Infinity,
    y1: -Infinity,
    cells: new Set<number>(),
  };
  for (let i = 0; i < dots.length; i += 4) {
    const [x, y, light, phase] = [
      dots[i] ?? NaN,
      dots[i + 1] ?? NaN,
      dots[i + 2] ?? NaN,
      dots[i + 3] ?? NaN,
    ];
    if (![x, y, light, phase].every(Number.isFinite)) {
      count.nonFinite += 1;
      continue;
    }
    // A figure may run off the right edge by part of a page (the mock's pages do); nothing is far away.
    if (x < -0.05 * width || x > 1.2 * width || y < -0.05 * height || y > 1.05 * height)
      count.outside += 1;
    if (light < 0 || light > 1.3) count.light += 1;
    if (light >= 0.3) {
      lit.n += 1;
      lit.x0 = Math.min(lit.x0, x);
      lit.x1 = Math.max(lit.x1, x);
      lit.y0 = Math.min(lit.y0, y);
      lit.y1 = Math.max(lit.y1, y);
      lit.cells.add(Math.floor((x / width) * 8) * 100 + Math.floor((y / height) * 8));
    }
  }
  const out: string[] = [];
  if (count.nonFinite) out.push(`${String(count.nonFinite)} dots with a value that is not finite`);
  if (count.outside)
    out.push(`${String(count.outside)} dots outside x -0.05W..1.2W, y -0.05H..1.05H`);
  if (count.light) out.push(`${String(count.light)} dots with light outside 0..1.3`);
  if (picture) {
    if (lit.n < 300) out.push(`only ${String(lit.n)} lit dots, at least 300 wanted`);
    if (lit.x1 - lit.x0 < 0.45 * width || lit.y1 - lit.y0 < 0.25 * height) {
      const spanW = ((lit.x1 - lit.x0) / width).toFixed(2);
      const spanH = ((lit.y1 - lit.y0) / height).toFixed(2);
      out.push(`lit dots span ${spanW}W x ${spanH}H, at least 0.45W x 0.25H wanted`);
    }
    if (lit.cells.size < 10)
      out.push(`lit dots in ${String(lit.cells.size)} of 64 cells, at least 10 wanted`);
  }
  return out;
}

describe.each([
  [1440, 900],
  [1024, 640],
] as const)("the dots of each scene at %i x %i", (width, height) => {
  // Wrong: dots on one point (the span and cell checks), too few lit, a NaN, a figure far off the window.
  it.each(SCENES)(
    "%s: 17,000 dots of x, y, light, phase, all finite, in the window's range and lit as the mock's, the same every time",
    (scene) => {
      const dots = sceneDots(scene, width, height);
      expect(dots).toBeInstanceOf(Float32Array);
      expect(dots).toHaveLength(DOT_COUNT * 4);
      expect(problemsOf(dots, width, height, scene !== "symbol"), scene).toEqual([]);
      expect(sceneDots(scene, width, height)).toEqual(dots);
    },
  );

  it("the four scenes are four different pictures, the symbol one being symbolDots", () => {
    const pictures = SCENES.map((scene) => sceneDots(scene, width, height));
    expect(pictures[0]).toEqual(symbolDots(width, height));
    for (let a = 0; a < pictures.length; a += 1)
      for (let b = a + 1; b < pictures.length; b += 1) expect(pictures[a]).not.toEqual(pictures[b]);
  });
});
