// What is drawn, for one window size: the page makes a new drawing when the size changes or a context returns.
import { hash } from "./hash";
import { DOT_FRAGMENT, DOT_VERTEX, SYMBOL_FRAGMENT, SYMBOL_VERTEX } from "./programs";
import { sceneLight, shownDots, type Light, type SceneName } from "./scenes";
import { DOT_COUNT, symbolBox } from "./scenes/symbol";

interface Frame {
  /** Seconds since the field began; the symbol settles from loose currents to calm in the first two. */
  seconds: number;
  /** 0 to 1 across the sweep into the Workspace. */
  sweep: number;
  /** The pointer in CSS pixels; far outside the window when there is none. */
  pointer: readonly [number, number];
  /** 0 to 1: how much of the symbol pass is drawn over the dots; at 0 it is skipped. Default 1. */
  hero?: number;
}
export interface Drawing {
  draw(frame: Frame): void;
  /**
   * Show another figure, lit as at `step` of its chapter. The dots move to it over MORPH_SECONDS, or at once
   * when `instant`. A drawing rebuilt for moving frames can place the figure instantly and keep its fill moving.
   */
  setScene(scene: SceneName, step?: number, instant?: boolean, moving?: boolean): void;
  dispose(): void;
}

const SETTLE_SECONDS = 1.9;
const CURRENT_START = 4; // the currents are already mid-flow at the first frame
const MORPH_SECONDS = 1.1;
// How quickly the lit part of a figure follows a step, per second.
const LIGHT_RATE = 4;
const RUNS_FILL_RATE = 0.13;
const RUNS_CYCLE = 1.25; // Hold once filled before starting the next cycle.
// Reserve the tenth figure-sized buffer for the dots caught during an interrupted morph.
const FIGURE_CACHE_LIMIT = 9;
const unit = (value: number) => Math.min(Math.max(value, 0), 1);
// A dot that stands still (a phase below zero) shines at about this share of its light, the shimmer's mean.
const STILL_LIGHT = 0.86;

const smooth = (from: number, to: number, value: number) => {
  const k = unit((value - from) / (to - from));
  return k * k * (3 - 2 * k);
};
/** A dot's light under a figure's settings, as the dot program works it out without the running wave. */
const shown = (strength: number, phase: number, [head, , , crest]: Light) => {
  if (phase < 0) return strength * STILL_LIGHT;
  const filled =
    crest === 0 ? Number(phase <= Math.fround(head)) : 1 - smooth(head, head + 0.02, phase);
  return strength * (0.2 + 0.8 * filled);
};

interface Morph {
  /** The dots where the morph set off, and where they are going. */
  from: Float32Array;
  to: Float32Array;
  /** Each dot's hash, how far the morph has gone, and the second and window height it is judged at. */
  hashes: Float32Array;
  progress: number;
  seconds: number;
  height: number;
  /** The light on the figure left, and on the figure going to. */
  lights: readonly [Light, Light];
}
/**
 * The dots of a morph under way as they are drawn now (the dot program's easing and drift, worked in the
 * same order), as a still figure: a new morph sets off from here and not from a figure not yet reached. Each
 * dot's light is the blend of the two lights, fixed, with a phase below zero.
 */
function caught({ from, to, hashes, progress, seconds, height, lights }: Morph) {
  const out = new Float32Array(DOT_COUNT * 4);
  const drift = (height / 150) * 13;
  for (let i = 0; i < DOT_COUNT; i += 1) {
    const [at, r] = [i * 4, hashes[i] ?? 0];
    const e = smooth(0, 1, progress * 1.6 - 0.6 * r);
    const [ax, ay, bx, by] = [from[at] ?? 0, from[at + 1] ?? 0, to[at] ?? 0, to[at + 1] ?? 0];
    const sway = Math.sin(e * Math.PI) * drift * (0.35 + r);
    out[at] = ax + (bx - ax) * e + sway * Math.sin(ay * 0.011 + r * 5 + seconds * 0.4);
    out[at + 1] = ay + (by - ay) * e + sway * Math.cos(ax * 0.009 + r * 4 - seconds * 0.3);
    const [before, after] = [
      shown(from[at + 2] ?? 0, from[at + 3] ?? 0, lights[0]),
      shown(to[at + 2] ?? 0, to[at + 3] ?? 0, lights[1]),
    ];
    out[at + 2] = (before + (after - before) * e) / STILL_LIGHT;
    out[at + 3] = -1;
  }
  return out;
}

function link(gl: WebGL2RenderingContext, sources: readonly [string, string]) {
  const program = gl.createProgram();
  const shaders = [gl.VERTEX_SHADER, gl.FRAGMENT_SHADER].map((stage, i) => {
    const shader = gl.createShader(stage);
    if (shader) {
      gl.shaderSource(shader, sources[i] ?? "");
      gl.compileShader(shader);
    }
    return shader;
  });
  const compiled = shaders.every((s) => s && gl.getShaderParameter(s, gl.COMPILE_STATUS));
  if (compiled)
    shaders.forEach((s) => {
      if (s) gl.attachShader(program, s);
    });
  if (compiled) gl.linkProgram(program);
  const linked = compiled && (gl.getProgramParameter(program, gl.LINK_STATUS) as boolean);
  shaders.forEach((s) => {
    if (s) gl.deleteShader(s);
  });
  if (!linked) gl.deleteProgram(program);
  return linked ? program : null;
}

export function createDrawing(
  gl: WebGL2RenderingContext,
  width: number,
  height: number,
): Drawing | null {
  if (!(width > 0) || !(height > 0)) return null;
  const dots = link(gl, [DOT_VERTEX, DOT_FRAGMENT]);
  const symbol = link(gl, [SYMBOL_VERTEX, SYMBOL_FRAGMENT]);
  if (!dots || !symbol) {
    if (dots) gl.deleteProgram(dots);
    if (symbol) gl.deleteProgram(symbol);
    return null;
  }

  // Ordinary vertex buffers: the figures (x, y, light, phase), each made when first shown and fixed for this
  // size, and one hash per dot. The DOM types say these cannot fail; a lost context returns null.
  const vertices = gl.createVertexArray() as WebGLVertexArrayObject | null;
  const buffers = [gl.createBuffer(), gl.createBuffer()] as (WebGLBuffer | null)[];
  const [first, hashes] = buffers;
  if (!vertices || !first || !hashes) {
    gl.deleteProgram(dots);
    gl.deleteProgram(symbol);
    buffers.forEach((b) => {
      if (b) gl.deleteBuffer(b);
    });
    if (vertices) gl.deleteVertexArray(vertices);
    return null;
  }
  const upload = (buffer: WebGLBuffer, data: Float32Array) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  };
  const overwrite = (buffer: WebGLBuffer, data: Float32Array) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
  };
  const aim = (buffer: WebGLBuffer, place: number, size: number) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.enableVertexAttribArray(place);
    gl.vertexAttribPointer(place, size, gl.FLOAT, false, 0, 0);
  };
  const figures = new Map<SceneName, WebGLBuffer>([["symbol", first]]);
  const hashValues = Float32Array.from({ length: DOT_COUNT }, (_, i) => hash(i));
  gl.bindVertexArray(vertices);
  upload(first, shownDots("symbol", width, height));
  upload(hashes, hashValues);
  // Both ends of a morph start on the symbol.
  aim(first, 0, 4);
  aim(hashes, 1, 1);
  aim(first, 2, 4);
  gl.bindVertexArray(null);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

  // The figure the dots are going to and its buffer, how far they have gone (and the second they set off,
  // known at the next frame), and the light: as it was on the figure they left, and on this one, whose head
  // follows the step.
  let to: SceneName = "symbol";
  let toBuffer = first;
  let fromBuffer = first;
  // The dots of the figure the morph set off from and of the one it goes to (the same until a morph), and
  // the buffer that holds the dots caught part way through one, made when first needed.
  let toData = shownDots("symbol", width, height);
  let fromData = toData;
  let parked: WebGLBuffer | null = null;
  let progress = 1;
  let startedAt: number | null = null;
  const calm = sceneLight({ scene: "symbol", step: 0 });
  let lightFrom: Light = calm;
  let lightTo: Light = calm;
  let head = calm[0];
  let runsMoving = false;
  let lastSeconds = 0;
  const lightNow = (): Light => [head, lightTo[1], lightTo[2], lightTo[3]];
  // The buffer of a figure, made on first use or recycled from an inactive scene when the cache is full.
  const figure = (scene: SceneName) => {
    const known = figures.get(scene);
    if (known) return known;
    const data = shownDots(scene, width, height);
    if (figures.size === FIGURE_CACHE_LIMIT) {
      for (const [previous, buffer] of figures) {
        if (buffer === fromBuffer || buffer === toBuffer) continue;
        overwrite(buffer, data);
        figures.delete(previous);
        figures.set(scene, buffer);
        return buffer;
      }
      throw new Error("The figure cache has no inactive buffer");
    }
    const made = gl.createBuffer() as WebGLBuffer | null;
    if (made) {
      upload(made, data);
      figures.set(scene, made);
    }
    return made;
  };

  // Where a change of figure sets off from: the figure the dots reached; or, part way through a morph, the
  // dots as they are drawn now, held in a buffer of their own.
  const origin = (instant: boolean, buffer: WebGLBuffer, data: Float32Array) => {
    if (instant) return { buffer, data };
    if (progress < 1) {
      const hadParked = parked !== null;
      parked ??= gl.createBuffer() as WebGLBuffer | null;
      if (parked) {
        const here = caught({
          from: fromData,
          to: toData,
          hashes: hashValues,
          progress,
          seconds: lastSeconds,
          height,
          lights: [lightFrom, lightNow()],
        });
        if (hadParked) overwrite(parked, here);
        else upload(parked, here);
        return { buffer: parked, data: here };
      }
    }
    return { buffer: toBuffer, data: toData };
  };

  const at = (program: WebGLProgram) => {
    const places = new Map<string, WebGLUniformLocation | null>();
    return (name: string) => {
      if (!places.has(name)) places.set(name, gl.getUniformLocation(program, name));
      return places.get(name) ?? null;
    };
  };
  const onDots = at(dots);
  const onSymbol = at(symbol);
  const box = symbolBox(width, height);

  return {
    draw({ seconds, sweep, pointer, hero = 1 }) {
      // A lost context or an empty buffer has nothing to draw on; the page draws again after a restore.
      if (gl.isContextLost() || !gl.drawingBufferWidth || !gl.drawingBufferHeight) return;
      const pixels = [gl.drawingBufferWidth, gl.drawingBufferHeight] as const;
      gl.viewport(0, 0, pixels[0], pixels[1]);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);

      if (progress < 1) {
        startedAt ??= seconds;
        progress = unit((seconds - startedAt) / MORPH_SECONDS);
      }
      const dt = Math.min(Math.max(seconds - lastSeconds, 0), 0.1);
      if (runsMoving) head = (seconds * RUNS_FILL_RATE) % RUNS_CYCLE;
      else head += (lightTo[0] - head) * (1 - Math.exp(-dt * LIGHT_RATE));
      lastSeconds = seconds;

      gl.useProgram(dots);
      gl.uniform2f(onDots("R"), width, height);
      gl.uniform2f(onDots("P"), pointer[0], pointer[1]);
      gl.uniform1f(onDots("t"), seconds);
      gl.uniform1f(onDots("c"), height / 150);
      gl.uniform1f(onDots("dpr"), pixels[0] / width);
      gl.uniform1f(onDots("m"), progress);
      gl.uniform4f(onDots("A"), ...lightFrom);
      gl.uniform4f(onDots("B"), ...lightNow());
      gl.bindVertexArray(vertices);
      gl.drawArrays(gl.POINTS, 0, DOT_COUNT);
      gl.bindVertexArray(null);

      // The symbol pass, blended over the dots by `hero` (premultiplied alpha), is skipped once it is gone.
      if (hero <= 0) return;
      gl.useProgram(symbol);
      gl.uniform1f(onSymbol("u_hero"), Math.min(hero, 1));
      gl.uniform2f(onSymbol("u_resolution"), pixels[0], pixels[1]);
      gl.uniform2f(onSymbol("u_mouse"), pointer[0] / height, pointer[1] / height);
      gl.uniform3f(onSymbol("u_box"), box.left / height, box.top / height, box.side / height);
      gl.uniform1f(onSymbol("u_settle"), (1 - Math.min(seconds / SETTLE_SECONDS, 1)) ** 3);
      gl.uniform1f(onSymbol("u_t"), CURRENT_START + seconds);
      gl.uniform1f(onSymbol("u_sweep"), sweep);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    setScene(scene, step = 0, instant = false, moving = !instant) {
      const buffer = figure(scene);
      if (!buffer) return;
      const next = sceneLight({ scene, step });
      if (scene !== to) {
        const data = shownDots(scene, width, height);
        const start = origin(instant, buffer, data);
        lightFrom = instant ? next : lightNow();
        gl.bindVertexArray(vertices);
        aim(start.buffer, 0, 4);
        aim(buffer, 2, 4);
        gl.bindVertexArray(null);
        fromData = start.data;
        fromBuffer = start.buffer;
        toData = data;
        to = scene;
        toBuffer = buffer;
        progress = instant ? 1 : 0;
        startedAt = null;
        head = next[0];
      }
      lightTo = next;
      runsMoving = scene === "runs" && moving;
      if (instant) head = next[0];
    },
    dispose() {
      gl.useProgram(null);
      gl.deleteProgram(dots);
      gl.deleteProgram(symbol);
      gl.deleteBuffer(hashes);
      if (parked) gl.deleteBuffer(parked);
      figures.forEach((b) => {
        gl.deleteBuffer(b);
      });
      gl.deleteVertexArray(vertices);
    },
  };
}
