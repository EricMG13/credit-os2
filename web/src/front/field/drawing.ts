// What is drawn, for one window size: the page makes a new drawing when the size changes or a context returns.
import { hash } from "./hash";
import { DOT_FRAGMENT, DOT_VERTEX, SYMBOL_FRAGMENT, SYMBOL_VERTEX } from "./programs";
import { sceneDots, sceneLight, type Light, type SceneName } from "./scenes";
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
   * when `instant`. The same figure at another step only changes the light, which follows over time.
   */
  setScene(scene: SceneName, step?: number, instant?: boolean): void;
  dispose(): void;
}

const SETTLE_SECONDS = 1.9;
const CURRENT_START = 4; // the currents are already mid-flow at the first frame
const MORPH_SECONDS = 1.1;
// How quickly the lit part of a figure follows a step, per second.
const LIGHT_RATE = 4;
const unit = (value: number) => Math.min(Math.max(value, 0), 1);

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
  const aim = (buffer: WebGLBuffer, place: number, size: number) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.enableVertexAttribArray(place);
    gl.vertexAttribPointer(place, size, gl.FLOAT, false, 0, 0);
  };
  const figures = new Map<SceneName, WebGLBuffer>([["symbol", first]]);
  gl.bindVertexArray(vertices);
  upload(first, sceneDots("symbol", width, height));
  upload(hashes, Float32Array.from({ length: DOT_COUNT }, (_, i) => hash(i)));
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
  let progress = 1;
  let startedAt: number | null = null;
  const calm = sceneLight({ scene: "symbol", step: 0 });
  let lightFrom: Light = calm;
  let lightTo: Light = calm;
  let head = calm[0];
  let lastSeconds = 0;
  const lightNow = (): Light => [head, lightTo[1], lightTo[2], lightTo[3]];
  // The buffer of a figure, made on first use; null where the context cannot make one.
  const figure = (scene: SceneName) => {
    const known = figures.get(scene);
    if (known) return known;
    const made = gl.createBuffer() as WebGLBuffer | null;
    if (made) {
      upload(made, sceneDots(scene, width, height));
      figures.set(scene, made);
    }
    return made;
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
      head += (lightTo[0] - head) * (1 - Math.exp(-dt * LIGHT_RATE));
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
    setScene(scene, step = 0, instant = false) {
      const buffer = figure(scene);
      if (!buffer) return;
      const next = sceneLight({ scene, step });
      if (scene !== to) {
        lightFrom = instant ? next : lightNow();
        gl.bindVertexArray(vertices);
        aim(instant ? buffer : toBuffer, 0, 4);
        aim(buffer, 2, 4);
        gl.bindVertexArray(null);
        to = scene;
        toBuffer = buffer;
        progress = instant ? 1 : 0;
        startedAt = null;
        head = next[0];
      }
      lightTo = next;
      if (instant) head = next[0];
    },
    dispose() {
      gl.useProgram(null);
      gl.deleteProgram(dots);
      gl.deleteProgram(symbol);
      gl.deleteBuffer(hashes);
      figures.forEach((b) => {
        gl.deleteBuffer(b);
      });
      gl.deleteVertexArray(vertices);
    },
  };
}
