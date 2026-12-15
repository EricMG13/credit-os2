// What is drawn, for one window size: the page makes a new drawing when the size changes or a context returns.
import { hash } from "./hash";
import { DOT_FRAGMENT, DOT_VERTEX, SYMBOL_FRAGMENT, SYMBOL_VERTEX } from "./programs";
import { DOT_COUNT, symbolBox, symbolDots } from "./scenes/symbol";

interface Frame {
  /** Seconds since the field began; the symbol settles from loose currents to calm in the first two. */
  seconds: number;
  /** 0 to 1 across the sweep into the Workspace. */
  sweep: number;
  /** The pointer in CSS pixels; far outside the window when there is none. */
  pointer: readonly [number, number];
}
export interface Drawing {
  draw(frame: Frame): void;
  dispose(): void;
}

const SETTLE_SECONDS = 1.9;
const CURRENT_START = 4; // the currents are already mid-flow at the first frame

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

  // Ordinary vertex buffers: the dots (x, y, light, phase) and one hash each, fixed for this size.
  // The DOM types say these cannot fail; a lost context returns null.
  const vertices = gl.createVertexArray() as WebGLVertexArrayObject | null;
  const buffers = [gl.createBuffer(), gl.createBuffer()] as (WebGLBuffer | null)[];
  if (!vertices || !buffers[0] || !buffers[1]) {
    gl.deleteProgram(dots);
    gl.deleteProgram(symbol);
    buffers.forEach((b) => {
      if (b) gl.deleteBuffer(b);
    });
    if (vertices) gl.deleteVertexArray(vertices);
    return null;
  }
  gl.bindVertexArray(vertices);
  const upload = (buffer: WebGLBuffer, data: Float32Array, at: number, size: number) => {
    gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, size, gl.FLOAT, false, 0, 0);
  };
  upload(buffers[0], symbolDots(width, height), 0, 4);
  upload(
    buffers[1],
    Float32Array.from({ length: DOT_COUNT }, (_, i) => hash(i)),
    1,
    1,
  );
  gl.bindVertexArray(null);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);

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
    draw({ seconds, sweep, pointer }) {
      // A lost context or an empty buffer has nothing to draw on; the page draws again after a restore.
      if (gl.isContextLost() || !gl.drawingBufferWidth || !gl.drawingBufferHeight) return;
      const pixels = [gl.drawingBufferWidth, gl.drawingBufferHeight] as const;
      gl.viewport(0, 0, pixels[0], pixels[1]);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);

      gl.useProgram(dots);
      gl.uniform2f(onDots("R"), width, height);
      gl.uniform2f(onDots("P"), pointer[0], pointer[1]);
      gl.uniform1f(onDots("t"), seconds);
      gl.uniform1f(onDots("c"), height / 150);
      gl.uniform1f(onDots("dpr"), pixels[0] / width);
      gl.bindVertexArray(vertices);
      // Until the next slice adds the blend, the opaque symbol pass below covers this whole point pass.
      gl.drawArrays(gl.POINTS, 0, DOT_COUNT);

      gl.useProgram(symbol);
      gl.uniform2f(onSymbol("u_resolution"), pixels[0], pixels[1]);
      gl.uniform2f(onSymbol("u_mouse"), pointer[0] / height, pointer[1] / height);
      gl.uniform3f(onSymbol("u_box"), box.left / height, box.top / height, box.side / height);
      gl.uniform1f(onSymbol("u_settle"), (1 - Math.min(seconds / SETTLE_SECONDS, 1)) ** 3);
      gl.uniform1f(onSymbol("u_t"), CURRENT_START + seconds);
      gl.uniform1f(onSymbol("u_sweep"), sweep);
      gl.bindVertexArray(null);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose() {
      gl.deleteProgram(dots);
      gl.deleteProgram(symbol);
      buffers.forEach((b) => {
        gl.deleteBuffer(b);
      });
      gl.deleteVertexArray(vertices);
    },
  };
}
