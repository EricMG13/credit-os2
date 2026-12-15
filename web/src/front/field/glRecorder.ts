// Recorder of every call made on the page's canvases, shared by the answer keys of the dot field and the
// explainer (part of the key: the implementer does not edit it). Not a test file. It sits on top of
// canvasDouble.ts and adds the order of the calls and what the dot pass reads.
import { vi } from "vitest";

export type Call = [string, unknown[]];
export type GlLog = Call[];

const ARRAY_BUFFER = 34962;
const POINTS = 0;
const DRAW_POINTS = /^drawArrays(Instanced)?$/;

/** A context whose every call is logged, in order, with its arguments, and passed on to the double. */
export function recordGl(real: WebGL2RenderingContext) {
  const log: GlLog = [];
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
  return { gl, log };
}

/**
 * Wrap every context the page asks a canvas for (call it before the page mounts; the double's own restore
 * undoes it after the test). `logs` holds one GlLog per WebGL canvas, `calls2d` the name of every call on a
 * 2D context, `glLog()` the first WebGL canvas's log.
 */
export function recordContexts() {
  const logs = new Map<HTMLCanvasElement, GlLog>();
  const calls2d: string[] = [];
  const wrapped = new WeakMap<object, unknown>();
  const real = HTMLCanvasElement.prototype.getContext as unknown as (...a: unknown[]) => object | null;
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (
    this: HTMLCanvasElement,
    ...args: [string]
  ) {
    const context = real.apply(this, args);
    if (!context) return context as never;
    if (!wrapped.has(context)) {
      if (args[0] === "webgl2") {
        const made = recordGl(context as WebGL2RenderingContext);
        logs.set(this, made.log);
        wrapped.set(context, made.gl);
      } else
        wrapped.set(
          context,
          new Proxy(context, {
            get(target, name, receiver) {
              const value = Reflect.get(target, name, receiver);
              return typeof value === "function" && typeof name === "string"
                ? (...a: unknown[]) => {
                    calls2d.push(name);
                    return value(...a);
                  }
                : value;
            },
          }),
        );
    }
    return wrapped.get(context) as never;
  });
  return { logs, calls2d, glLog: () => [...logs.values()][0] ?? [] };
}

interface Pointer {
  buffer: object | null;
  size: number;
  stride: number;
  offset: number;
}
const bytesOf = (data: unknown): Uint8Array =>
  typeof data === "number"
    ? new Uint8Array(data)
    : ArrayBuffer.isView(data)
      ? new Uint8Array(data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength))
      : new Uint8Array(data instanceof ArrayBuffer ? data.slice(0) : 0);

/**
 * What the last point draw of the log (the dot pass) read: one Float32Array per attribute of the bound
 * vertex array, in attribute order, taken from the buffer each is pointed at, at the time of the draw.
 * It replays bindBuffer, bufferData, bufferSubData, bindVertexArray and vertexAttribPointer, so a scene
 * changed by uploading, by patching (bufferSubData) or by binding another pre-uploaded buffer all show.
 * Empty when the log holds no point draw. `upto` cuts the log (a length taken earlier).
 */
export function dotReads(log: GlLog, upto = log.length): Float32Array[] {
  const data = new Map<object, Uint8Array>();
  const vaos = new Map<object | null, Map<number, Pointer>>();
  let array: object | null = null;
  let vao: object | null = null;
  let reads: Float32Array[] = [];
  for (const [name, args] of log.slice(0, upto)) {
    if (name === "bindBuffer" && args[0] === ARRAY_BUFFER) array = args[1] as object | null;
    else if (name === "bindVertexArray") vao = args[0] as object | null;
    else if (name === "bufferData" && args[0] === ARRAY_BUFFER && array) data.set(array, bytesOf(args[1]));
    else if (name === "bufferSubData" && args[0] === ARRAY_BUFFER && array)
      data.get(array)?.set(bytesOf(args[2]), Number(args[1]));
    else if (name === "vertexAttribPointer") {
      const [index, size, , , stride, offset] = args as number[];
      const pointers = vaos.get(vao) ?? new Map<number, Pointer>();
      pointers.set(index as number, {
        buffer: array,
        size: size as number,
        stride: (stride as number) || (size as number) * 4,
        offset: offset as number,
      });
      vaos.set(vao, pointers);
    } else if (DRAW_POINTS.test(name) && args[0] === POINTS) {
      const [first, count] = [Number(args[1]), Number(args[2])];
      reads = [...(vaos.get(vao) ?? new Map<number, Pointer>())]
        .sort(([a], [b]) => a - b)
        .map(([, p]) => {
          const bytes = p.buffer ? data.get(p.buffer) : undefined;
          const out = new Float32Array(count * p.size);
          if (bytes) {
            const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
            for (let i = 0; i < count; i += 1)
              for (let j = 0; j < p.size; j += 1) {
                const at = p.offset + (first + i) * p.stride + j * 4;
                if (at + 4 <= bytes.byteLength) out[i * p.size + j] = view.getFloat32(at, true);
              }
          }
          return out;
        });
    }
  }
  return reads;
}

/** Whether two reads (as dotReads gives them) hold the same numbers, attribute by attribute. */
export function sameReads(a: Float32Array[], b: Float32Array[]): boolean {
  return (
    a.length === b.length &&
    a.every((x, i) => {
      const y = b[i] as Float32Array;
      return x.length === y.length && x.every((v, j) => v === y[j]);
    })
  );
}
