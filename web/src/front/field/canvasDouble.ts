// Recording double of the page's canvases, shared by the dot field's answer keys. Not a test file.
// Modelled (MDN): a canvas that gave one kind of context gives null for another; a lost context needs its
// default prevented; after a restore every object made before is invalid and the bound state is empty; a
// fragment shader integer is 16-bit unless the source says `precision highp int;`.
import { act, cleanup, render } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, beforeEach, expect, vi } from "vitest";

interface Owned {
  epoch: number;
  kind: string;
  linked?: boolean;
  stage?: number;
}
interface Draw {
  program: Owned;
  count: number;
}
const REAL = Object.fromEntries(
  "NO_ERROR:0 NONE:0 ZERO:0 ONE:1 POINTS:0 LINES:1 TRIANGLES:4 TRIANGLE_STRIP:5 TRIANGLE_FAN:6 FLOAT:5126 UNSIGNED_BYTE:5121 UNSIGNED_SHORT:5123 UNSIGNED_INT:5125 ARRAY_BUFFER:34962 STATIC_DRAW:35044 DYNAMIC_DRAW:35048 VERTEX_SHADER:35633 FRAGMENT_SHADER:35632 COMPILE_STATUS:35713 LINK_STATUS:35714 BLEND:3042 SRC_ALPHA:770 ONE_MINUS_SRC_ALPHA:771 COLOR_BUFFER_BIT:16384 CONTEXT_LOST_WEBGL:37442"
    .split(" ")
    .map((pair) => pair.split(":") as [string, string])
    .map(([name, value]) => [name, Number(value)]),
) as Record<string, number | undefined>;
const constant = (name: string) => {
  let value = 7;
  for (let i = 0; i < name.length; i += 1)
    value = ((value * 31 + name.charCodeAt(i)) % 65521) + 70000;
  return REAL[name] ?? value;
};
const DRAW_GL = /^draw(Arrays|Elements|ArraysInstanced|ElementsInstanced|RangeElements)$/;
const DRAW_2D = /^(fill|fillRect|stroke|strokeRect|drawImage|putImageData|fillText|strokeText)$/;
const isOwned = (value: unknown): value is Owned =>
  typeof value === "object" && value !== null && "epoch" in value;
const flat = (values: unknown[]): number[] =>
  values.flatMap((v) =>
    typeof v === "number"
      ? [v]
      : ArrayBuffer.isView(v) || Array.isArray(v)
        ? Array.from(v as ArrayLike<number>)
        : [],
  );

export class GlState {
  epoch = 0;
  lost = false;
  made: Owned[] = [];
  deleted = new Set<object>();
  draws: Draw[] = [];
  uploads: number[] = [];
  uniforms: number[][] = [];
  sources: { stage: number | undefined; text: string }[] = [];
  current: Owned | null = null;
  stale = 0;
  badDraws = 0;
  drawsWhileLost = 0;
  of = (kind: string) => this.made.filter((o) => o.kind === kind);
}
class World {
  gl = new Map<HTMLCanvasElement, { state: GlState; context: WebGL2RenderingContext }>();
  ctx2d = new Map<HTMLCanvasElement, { draws: number; context: CanvasRenderingContext2D }>();
  kind = new Map<HTMLCanvasElement, string>();
}
export const env = {
  reduced: false,
  hidden: false,
  webgl2: true,
  failCompile: false,
  failLink: false,
  /** A kind of object ("vertexArray", "buffer") the context fails to create, as a real one can; "" for none. */
  nullKind: "",
  width: 1440,
  height: 900,
  ratio: 2,
};
const sim = {
  world: new World(),
  pending: new Map<number, FrameRequestCallback>(),
  requested: 0,
  live: new Set<string>(),
};
const restores: (() => void)[] = [];

function define(target: object, name: string, value: unknown, get = false) {
  const before = Object.getOwnPropertyDescriptor(target, name);
  Object.defineProperty(
    target,
    name,
    get
      ? { configurable: true, get: value as () => unknown }
      : { configurable: true, writable: true, value },
  );
  restores.push(() => {
    if (before) Object.defineProperty(target, name, before);
    else Reflect.deleteProperty(target, name);
  });
}

function makeGl(canvas: HTMLCanvasElement, s: GlState): WebGL2RenderingContext {
  const make = (kind: string) => () => {
    if (s.lost || env.nullKind === kind) return null;
    const object: Owned = { epoch: s.epoch, kind };
    s.made.push(object);
    return object;
  };
  const own: Record<string, (...args: unknown[]) => unknown> = {
    createProgram: make("program"),
    createBuffer: make("buffer"),
    createVertexArray: make("vertexArray"),
    createTexture: make("texture"),
    createShader: (stage) => {
      const shader = make("shader")();
      if (shader) shader.stage = stage as number;
      return shader;
    },
    linkProgram: (program) => {
      (program as Owned).linked = true;
    },
    useProgram: (program) => {
      s.current = program as Owned | null;
    },
    shaderSource: (shader, text) => {
      s.sources.push({ stage: (shader as Owned | null)?.stage, text: String(text) });
    },
    bufferData: () => s.uploads.push(s.epoch),
    getUniformLocation: () => ({ epoch: s.epoch, kind: "location" }),
    getAttribLocation: () => 0,
    getShaderParameter: (_shader, name) =>
      name === constant("COMPILE_STATUS") ? !env.failCompile : true,
    getProgramParameter: (_program, name) =>
      name === constant("LINK_STATUS") ? !env.failLink : true,
    getShaderInfoLog: () => (env.failCompile ? "error" : ""),
    getProgramInfoLog: () => (env.failLink ? "error" : ""),
    isContextLost: () => s.lost,
    getError: () => (s.lost ? constant("CONTEXT_LOST_WEBGL") : 0),
    getExtension: () => null,
  };
  const count = (name: string, a: unknown[]) =>
    name === "drawArrays"
      ? Number(a[2])
      : name === "drawArraysInstanced"
        ? Number(a[2]) * Number(a[3])
        : name === "drawElements"
          ? Number(a[1])
          : name === "drawElementsInstanced"
            ? Number(a[1]) * Number(a[4])
            : Number(a[3]);
  return new Proxy<object>(
    {},
    {
      get(_target, name) {
        if (typeof name !== "string") return undefined;
        if (/^[A-Z][A-Z0-9_]*$/.test(name)) return constant(name);
        if (name === "canvas") return canvas;
        if (name === "drawingBufferWidth") return canvas.width;
        if (name === "drawingBufferHeight") return canvas.height;
        return (...args: unknown[]) => {
          if (/^delete/.test(name)) args.forEach((a) => a && s.deleted.add(a));
          else if (
            !/^(detachShader|is[A-Z])/.test(name) &&
            args.some((a) => isOwned(a) && (a.epoch !== s.epoch || s.deleted.has(a)))
          )
            s.stale += 1;
          if (name.startsWith("uniform")) s.uniforms.push(flat(args.slice(1)));
          if (DRAW_GL.test(name)) {
            if (s.lost) s.drawsWhileLost += 1;
            else if (!s.current?.linked || s.current.epoch !== s.epoch || s.deleted.has(s.current))
              s.badDraws += 1;
            else s.draws.push({ program: s.current, count: count(name, args) });
          }
          return own[name]?.(...args);
        };
      },
      set: () => true,
    },
  ) as WebGL2RenderingContext;
}

function make2d(canvas: HTMLCanvasElement, state: { draws: number }) {
  const image = (w: unknown, h: unknown) => ({
    data: new Uint8ClampedArray(Number(w) * Number(h) * 4),
    width: w,
    height: h,
  });
  return new Proxy<object>(
    {},
    {
      get(_target, name) {
        if (typeof name !== "string") return undefined;
        if (name === "canvas") return canvas;
        if (name === "createImageData")
          return (a: unknown, b?: unknown) => (typeof a === "object" ? a : image(a, b));
        if (name === "getImageData")
          return (_x: unknown, _y: unknown, w: unknown, h: unknown) => image(w, h);
        if (/^create(Linear|Radial|Conic)Gradient$/.test(name))
          return () => ({ addColorStop: () => undefined });
        return () => {
          if (DRAW_2D.test(name)) state.draws += 1;
        };
      },
      set: () => true,
    },
  ) as CanvasRenderingContext2D;
}

const objectOf = (value: unknown) =>
  typeof value === "object" && value !== null ? (value as AddEventListenerOptions) : undefined;

function track(target: EventTarget, label: string) {
  const ids = new WeakMap<object, number>();
  let count = 0;
  const key = (type: string, listener: object, options?: boolean | AddEventListenerOptions) => {
    if (!ids.has(listener)) ids.set(listener, (count += 1));
    const capture = objectOf(options)?.capture ?? options === true;
    return [label, type, ids.get(listener), capture].join(":");
  };
  const add = target.addEventListener.bind(target);
  const remove = target.removeEventListener.bind(target);
  vi.spyOn(target, "addEventListener").mockImplementation((type, listener, options) => {
    const opts = objectOf(options);
    if (listener && opts?.once !== true && opts?.signal?.aborted !== true) {
      const id = key(type, listener, options);
      sim.live.add(id);
      opts?.signal?.addEventListener("abort", () => sim.live.delete(id), { once: true });
    }
    add(type, listener, options);
  });
  vi.spyOn(target, "removeEventListener").mockImplementation((type, listener, options) => {
    if (listener) sim.live.delete(key(type, listener, options));
    remove(type, listener, options);
  });
}

/** Install the doubles around every test of the calling file. */
export function installDoubles() {
  beforeEach(() => {
    Object.assign(env, {
      reduced: false,
      hidden: false,
      webgl2: true,
      failCompile: false,
      failLink: false,
      nullKind: "",
      width: 1440,
      height: 900,
      ratio: 2,
    });
    Object.assign(sim, { world: new World(), pending: new Map(), requested: 0, live: new Set() });
    render(createElement("div")).unmount(); // React's own first-use document listener stays out of the count.
    vi.useFakeTimers({
      toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date", "performance"],
    });
    vi.advanceTimersByTime(5000);
    define(
      HTMLCanvasElement.prototype,
      "getContext",
      function (this: HTMLCanvasElement, kind: string) {
        const granted = sim.world.kind.get(this);
        if (granted !== undefined && granted !== kind) return null;
        if (kind === "webgl2" && env.webgl2) {
          sim.world.kind.set(this, kind);
          const state = new GlState();
          const made = sim.world.gl.get(this) ?? { state, context: makeGl(this, state) };
          sim.world.gl.set(this, made);
          return made.context;
        }
        if (kind === "2d") {
          sim.world.kind.set(this, kind);
          const record = { draws: 0 } as { draws: number; context: CanvasRenderingContext2D };
          const made =
            sim.world.ctx2d.get(this) ?? Object.assign(record, { context: make2d(this, record) });
          sim.world.ctx2d.set(this, made);
          return made.context;
        }
        return null;
      },
    );
    define(HTMLCanvasElement.prototype, "getBoundingClientRect", () => ({
      x: 0,
      y: 0,
      left: 0,
      top: 0,
      right: env.width,
      bottom: env.height,
      width: env.width,
      height: env.height,
      toJSON: () => ({}),
    }));
    define(HTMLCanvasElement.prototype, "clientWidth", () => env.width, true);
    define(HTMLCanvasElement.prototype, "clientHeight", () => env.height, true);
    let nextId = 1;
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      sim.requested += 1;
      sim.pending.set(nextId, callback);
      return nextId++;
    });
    vi.stubGlobal("cancelAnimationFrame", (id: number) => sim.pending.delete(id));
    define(window, "innerWidth", () => env.width, true);
    define(window, "innerHeight", () => env.height, true);
    define(window, "devicePixelRatio", () => env.ratio, true);
    define(document, "hidden", () => env.hidden, true);
    define(document, "visibilityState", () => (env.hidden ? "hidden" : "visible"), true);
    define(window, "matchMedia", (query: string) => ({
      matches: /prefers-reduced-motion:\s*reduce/.test(query) && env.reduced,
      media: query,
      onchange: null,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
      addListener: () => undefined,
      removeListener: () => undefined,
      dispatchEvent: () => false,
    }));
    track(window, "window");
    track(document, "document");
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.useRealTimers();
    while (restores.length) restores.pop()?.();
  });
}

export const glStateOf = (canvas: HTMLCanvasElement) => sim.world.gl.get(canvas)?.state as GlState;
export const states = () => [...sim.world.gl.values()].map((made) => made.state);
export const glCanvas = () => [...sim.world.gl.keys()][0] as HTMLCanvasElement;
const sum = (pick: (s: GlState) => number) => states().reduce((total, s) => total + pick(s), 0);
export const created = () => sum((s) => s.of("program").length);
export const linked = () => sum((s) => s.of("program").filter((p) => p.linked).length);
export const draws = () => sum((s) => s.draws.length);
export const pendingNow = () => sim.pending.size;
export const requestedNow = () => sim.requested;
export const liveListeners = () => [...sim.live];
export const wellFormed = () => [
  sum((s) => s.stale),
  sum((s) => s.badDraws),
  sum((s) => s.drawsWhileLost),
];
const stills = () => [...sim.world.ctx2d].filter(([canvas]) => !sim.world.gl.has(canvas));
export const stillDraws = () => stills().reduce((total, [, ctx]) => total + ctx.draws, 0);
/** Shown means mounted and not hidden by the `hidden` attribute or inline style, on the canvas or an ancestor; a class alone does not count. */
function shown(canvas: HTMLCanvasElement) {
  if (!canvas.isConnected || canvas.width <= 0 || canvas.height <= 0) return false;
  for (let el: HTMLElement | null = canvas; el; el = el.parentElement)
    if (
      el.hidden ||
      el.style.display === "none" ||
      el.style.visibility === "hidden" ||
      el.style.opacity === "0"
    )
      return false;
  return true;
}
export const stillShown = () => stills().some(([canvas]) => shown(canvas));
/** The shown still is not 0 x 0, not the default 300 x 150, and has the window's shape within one pixel. */
export function expectStillSized() {
  const canvas = stills().find(([c]) => shown(c))?.[0] as HTMLCanvasElement;
  expect([canvas.width, canvas.height]).not.toEqual([300, 150]);
  expect(Math.abs(canvas.height - (canvas.width * env.height) / env.width)).toBeLessThanOrEqual(1);
}
export const near = (actual: number, expected: number, tolerance = 2) => {
  expect(Math.abs(actual - expected)).toBeLessThanOrEqual(tolerance);
};
/** One frame's draws: two distinct linked programs, one of 17,000 dots, the other of at least three vertices. */
export function expectTwoDraws(entries: Draw[]) {
  expect(entries).toHaveLength(2);
  expect(new Set(entries.map((e) => e.program)).size).toBe(2);
  expect(entries.map((e) => e.count).sort((a, b) => a - b)[1]).toBe(17000);
  expect(entries.map((e) => e.count).sort((a, b) => a - b)[0]).toBeGreaterThanOrEqual(3);
}
export const frame = () => {
  const before = states().flatMap((s) => s.draws).length;
  step(16);
  return states()
    .flatMap((s) => s.draws)
    .slice(before);
};

/** Advance the clock and run every pending frame once, as the browser would. */
export function step(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
    const batch = [...sim.pending.values()];
    sim.pending.clear();
    const stamp = performance.now();
    for (const callback of batch) callback(stamp);
  });
}
export function run(ms: number, each = 16) {
  for (let spent = 0; spent < ms; spent += each) step(Math.min(each, ms - spent));
}
/** Timers only, no frame: for "at once" checks. */
export function settle(ms = 0) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}
export function visibility(hidden: boolean) {
  env.hidden = hidden;
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}
export function lose() {
  const event = new Event("webglcontextlost", { cancelable: true });
  const state = glStateOf(glCanvas());
  state.lost = true;
  state.current = null;
  act(() => {
    glCanvas().dispatchEvent(event);
  });
  return event;
}
export function restore() {
  const state = glStateOf(glCanvas());
  state.epoch += 1;
  state.lost = false;
  state.current = null;
  act(() => {
    glCanvas().dispatchEvent(new Event("webglcontextrestored"));
  });
}
export function resize(width: number, height: number) {
  Object.assign(env, { width, height });
  act(() => {
    window.dispatchEvent(new Event("resize"));
  });
}
