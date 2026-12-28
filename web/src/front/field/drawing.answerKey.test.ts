// Answer key for the drawing (plan row KW2.1 shader source, spec section 10 programs). What is drawn is
// proven in the browser; here the recording double shows which calls are made.
import { describe, expect, it } from "vitest";
import { expectTwoDraws, glStateOf, env, installDoubles, wellFormed, states } from "./canvasDouble";
import { createDrawing } from "./drawing";

installDoubles();

const START = { seconds: 1, sweep: 0, pointer: [-999, -999] as const };
function open() {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl2") as WebGL2RenderingContext;
  return { gl, state: glStateOf(canvas), drawing: createDrawing(gl, 1440, 900) };
}
/** The uniform values sent by the first draw of a fresh drawing. */
function firstDraw(
  change: Partial<{ seconds: number; sweep: number; pointer: readonly [number, number] }>,
) {
  const { state, drawing } = open();
  state.uniforms = [];
  drawing?.draw({ ...START, ...change });
  return JSON.stringify(state.uniforms);
}

describe("two programs and what a draw does", () => {
  it("makes two distinct linked programs, and a draw is the dots (17,000) and the symbol (3 or more)", () => {
    const { state, drawing } = open();
    expect(drawing).not.toBeNull();
    expect(state.of("program")).toHaveLength(2);
    expect(state.of("program").every((p) => p.linked)).toBe(true);
    for (const sweep of [0, 0.5, 1]) {
      state.draws = [];
      drawing?.draw({ ...START, sweep });
      expectTwoDraws(state.draws);
    }
    expect(wellFormed()).toEqual([0, 0, 0]);
  });

  it("sends the time, the sweep and the pointer to the graphics card, each on its own", () => {
    const base = firstDraw({});
    expect(firstDraw({})).toBe(base);
    expect(firstDraw({ seconds: 2 })).not.toBe(base);
    expect(firstDraw({ sweep: 0.5 })).not.toBe(base);
    expect(firstDraw({ pointer: [100, 50] })).not.toBe(base);
  });
});

describe("the shader source", () => {
  it("hashes with unsigned integers: both multipliers in one shader, highp int in the fragment shader, no fract(sin(", () => {
    open();
    const sources = states().flatMap((s) => s.sources);
    expect(sources.length).toBeGreaterThanOrEqual(4);
    expect(
      sources.some(({ text }) => /0x7feb352du?\b/i.test(text) && /0x846ca68bu?\b/i.test(text)),
    ).toBe(true);
    for (const { stage, text } of sources) {
      expect(text).not.toMatch(/fract\s*\(\s*sin\s*\(/);
      if (stage === 35632 && /0x7feb352d|0x846ca68b/i.test(text))
        expect(text).toMatch(/precision\s+highp\s+int\s*;/);
    }
  });
});

describe("failure and cleaning up", () => {
  it.each(["failCompile", "failLink"] as const)(
    "gives null, not an exception, on %s, and leaves nothing behind",
    (mode) => {
      env[mode] = true;
      const { state, drawing } = open();
      expect(drawing).toBeNull();
      for (const kind of ["program", "buffer", "vertexArray", "texture"])
        expect(state.of(kind).filter((o) => !state.deleted.has(o))).toEqual([]);
    },
  );

  it("dispose deletes every program, buffer, vertex array and texture it made", () => {
    const { state, drawing } = open();
    expect(state.of("program").length).toBeGreaterThan(0);
    drawing?.draw(START);
    drawing?.dispose();
    for (const kind of ["program", "buffer", "vertexArray", "texture"])
      expect(state.of(kind).filter((o) => !state.deleted.has(o))).toEqual([]);
  });
});

describe("an object the context cannot create", () => {
  it.each(["vertexArray", "buffer"])(
    "gives null, not an exception, when %s comes back null, and leaves nothing behind",
    (kind) => {
      env.nullKind = kind;
      const { state, drawing } = open();
      expect(drawing).toBeNull();
      expect(state.of("program")).toHaveLength(2);
      for (const k of ["program", "buffer", "vertexArray", "texture"])
        expect(state.of(k).filter((o) => !state.deleted.has(o))).toEqual([]);
    },
  );

  it("gives null for a width or height that is not positive", () => {
    for (const [width, height] of [
      [0, 900],
      [1440, 0],
      [-1440, 900],
      [1440, -900],
    ] as const) {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") as WebGL2RenderingContext;
      expect(createDrawing(gl, width, height)).toBeNull();
    }
  });
});

describe("a draw with nothing to draw on", () => {
  it("draws nothing, sets no uniform, while the context is lost", () => {
    const { state, drawing } = open();
    state.lost = true;
    state.draws = [];
    state.uniforms = [];
    drawing?.draw(START);
    expect(state.draws).toEqual([]);
    expect(state.uniforms).toEqual([]);
    expect(state.drawsWhileLost).toBe(0);
  });

  it.each(["width", "height"] as const)(
    "draws nothing, sets no uniform, when the drawing buffer's %s is 0",
    (side) => {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") as WebGL2RenderingContext;
      const state = glStateOf(canvas);
      const drawing = createDrawing(gl, 1440, 900);
      canvas[side] = 0;
      state.draws = [];
      state.uniforms = [];
      drawing?.draw(START);
      expect(state.draws).toEqual([]);
      expect(state.uniforms).toEqual([]);
    },
  );
});
