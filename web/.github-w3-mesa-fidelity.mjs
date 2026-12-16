import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const sourcePath = "web/src/front/field/programs.ts";
const approvedHead = "e74caf22f36f4378c4dd456202a54225375bc85e";
const before = execFileSync("git", ["show", `${approvedHead}:${sourcePath}`], { encoding: "utf8" });
const after = await readFile(`../${sourcePath}`, "utf8");
function shader(source, symbol) {
  const start = source.indexOf(`export const ${symbol} = \``);
  assert.ok(start >= 0, symbol);
  return source.slice(start).split("\`")[1];
}
const vertex = shader(before, "SYMBOL_VERTEX");
assert.equal(shader(after, "SYMBOL_VERTEX"), vertex);
const fragments = [shader(before, "SYMBOL_FRAGMENT"), shader(after, "SYMBOL_FRAGMENT")];
assert.notEqual(fragments[0], fragments[1]);

const channel = process.argv[2];
const browser = await chromium.launch({ channel });
try {
  const page = await browser.newPage();
  const differences = await page.evaluate(
    ({ vertex, fragments }) => {
      const canvas = document.createElement("canvas");
      canvas.width = 1920;
      canvas.height = 1080;
      const gl = canvas.getContext("webgl2", { antialias: false, preserveDrawingBuffer: true });
      if (!gl || gl.drawingBufferWidth !== 1920 || gl.drawingBufferHeight !== 1080) {
        throw new Error("A full 1920×1080 WebGL2 drawing buffer is required");
      }
      const compile = (type, source) => {
        const code = gl.createShader(type);
        gl.shaderSource(code, source);
        gl.compileShader(code);
        if (!gl.getShaderParameter(code, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(code));
        return code;
      };
      const simpleVertex = compile(gl.VERTEX_SHADER, vertex);
      const programs = fragments.map((fragment) => {
        const program = gl.createProgram();
        gl.attachShader(program, simpleVertex);
        gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fragment));
        gl.linkProgram(program);
        if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
        return program;
      });
      const cases = [
        { time: 4, settle: 1, sweep: 0, hero: 1, mouse: [-1, -1] },
        { time: 7, settle: 0, sweep: 0, hero: 1, mouse: [0.25, 0.4] },
        { time: 7, settle: 0, sweep: 0, hero: 0.5, mouse: [1.3, 0.6] },
        { time: 7.55, settle: 0, sweep: 0.5, hero: 1, mouse: [0.45, 0.7] },
        { time: 7.88, settle: 0, sweep: 0.8, hero: 0.5, mouse: [0.8, 0.4] },
        { time: 8.1, settle: 0, sweep: 1, hero: 1, mouse: [0.8, 0.4] },
      ];
      return cases.map((one) => {
        const buffers = programs.map((program) => {
          gl.useProgram(program);
          const at = (name) => gl.getUniformLocation(program, name);
          gl.uniform2f(at("u_resolution"), canvas.width, canvas.height);
          gl.uniform2f(at("u_mouse"), ...one.mouse);
          gl.uniform3f(at("u_box"), (canvas.width * 0.2) / canvas.height, 0.27, 0.42);
          gl.uniform1f(at("u_settle"), one.settle);
          gl.uniform1f(at("u_t"), one.time);
          gl.uniform1f(at("u_sweep"), one.sweep);
          gl.uniform1f(at("u_hero"), one.hero);
          gl.drawArrays(gl.TRIANGLES, 0, 3);
          const pixels = new Uint8Array(4 * canvas.width * canvas.height);
          gl.readPixels(0, 0, canvas.width, canvas.height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
          if (gl.getError() !== gl.NO_ERROR) throw new Error("WebGL pixel capture failed");
          return pixels;
        });
        let differingPixels = 0;
        let largestChannelDifference = 0;
        for (let i = 0; i < buffers[0].length; i += 4) {
          const change = Math.max(
            Math.abs(buffers[0][i] - buffers[1][i]),
            Math.abs(buffers[0][i + 1] - buffers[1][i + 1]),
            Math.abs(buffers[0][i + 2] - buffers[1][i + 2]),
            Math.abs(buffers[0][i + 3] - buffers[1][i + 3]),
          );
          if (change) differingPixels++;
          largestChannelDifference = Math.max(largestChannelDifference, change);
        }
        return { ...one, differingPixels, largestChannelDifference };
      });
    },
    { vertex, fragments },
  );
  console.log(JSON.stringify({ channel, approvedHead, dimensions: [1920, 1080], differences }, null, 2));
  assert.equal(differences.length, 6);
  assert.ok(differences.every((one) => one.differingPixels === 0), "Shader pixels differ from #793");
} finally {
  await browser.close();
}
