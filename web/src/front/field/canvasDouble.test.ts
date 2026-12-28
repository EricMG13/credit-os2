// The recording double's own helpers, so the keys that lean on them can trust what they report.
import { describe, expect, it } from "vitest";
import * as double from "./canvasDouble";
import type { GlState } from "./canvasDouble";
import { createDrawing } from "./drawing";

double.installDoubles();

function startLoop() {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl2") as WebGL2RenderingContext;
  const drawing = createDrawing(gl, 1440, 900);
  const again = () => {
    drawing?.draw({ seconds: 1, sweep: 0, pointer: [-999, -999] });
    requestAnimationFrame(again);
  };
  requestAnimationFrame(again);
  return canvas;
}

describe("the double's frames, counts and events", () => {
  it("runs each pending frame once per step and counts programs, requests and draws", () => {
    startLoop();
    expect([
      double.created(),
      double.linked(),
      double.requestedNow(),
      double.pendingNow(),
      double.draws(),
    ]).toEqual([2, 2, 1, 1, 0]);
    expect(double.frame()).toHaveLength(2);
    double.step(16);
    double.run(32);
    expect([double.requestedNow(), double.draws()]).toEqual([5, 8]);
  });

  it("reports hiding, a lost and a returned context, a resize, listeners and timers", () => {
    const canvas = startLoop();
    double.visibility(true);
    expect(document.hidden).toBe(true);
    double.visibility(false);
    expect(double.lose().defaultPrevented).toBe(false);
    expect(double.glCanvas()).toBe(canvas);
    const state: GlState = double.glStateOf(canvas);
    expect([state.lost, state.of("program").length]).toEqual([true, 2]);
    double.restore();
    expect(double.glStateOf(canvas).epoch).toBe(1);
    double.resize(1280, 720);
    expect(window.innerWidth).toBe(1280);
    const listener = () => undefined;
    window.addEventListener("resize", listener);
    expect(double.liveListeners().length).toBeGreaterThan(0);
    window.removeEventListener("resize", listener);
    double.settle(5);
    double.near(window.innerHeight, 721);
  });

  it("counts flat-canvas draws and shows only a still that is mounted and not hidden", () => {
    const flat = document.createElement("canvas");
    [flat.width, flat.height] = [1440, 900];
    flat.getContext("2d")?.fillRect(0, 0, 1, 1);
    document.body.append(flat);
    expect([double.stillDraws(), double.stillShown()]).toEqual([1, true]);
    double.expectStillSized();
    flat.hidden = true;
    expect(double.stillShown()).toBe(false);
    flat.remove();
  });
});
