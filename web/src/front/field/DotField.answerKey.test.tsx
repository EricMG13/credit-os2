// Answer key for plan row KW2.3: the dot field's life cycle, with the recording double of the canvases.
import { act } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  env,
  created,
  draws,
  expectStillSized,
  expectTwoDraws,
  frame,
  glCanvas,
  glStateOf,
  linked,
  liveListeners,
  lose,
  near,
  pendingNow,
  requestedNow,
  resize,
  restore,
  run,
  states,
  step,
  stillDraws,
  stillShown,
  installDoubles,
  visibility,
  wellFormed,
} from "./canvasDouble";
import { mount } from "./mount";

installDoubles();
const CLEAN = [0, 0, 0];
const noLoop = () => {
  expect([requestedNow(), pendingNow()]).toEqual([0, 0]);
};

describe("one canvas, two programs, the pixel-ratio rule", () => {
  it("makes one context and two linked programs; a frame is two draws", () => {
    mount();
    expect(states()).toHaveLength(1);
    expect([created(), linked(), pendingNow()]).toEqual([2, 2, 1]);
    expectTwoDraws(frame());
    expect(pendingNow()).toBe(1);
    expect(wellFormed()).toEqual(CLEAN);
  });

  it.each([
    [1440, 900, 2, 1.757],
    [1280, 720, 3, 2],
  ])(
    "sizes the canvas %i x %i at device ratio %i by the rule",
    (width, height, ratio, expected) => {
      Object.assign(env, { width, height, ratio });
      mount();
      near(glCanvas().width, width * expected);
      near(glCanvas().height, height * expected);
    },
  );

  it("under StrictMode keeps one context, two live programs and one pending frame", () => {
    mount(true);
    expect(states()).toHaveLength(1);
    expect(
      glStateOf(glCanvas())
        .of("program")
        .filter((p) => !glStateOf(glCanvas()).deleted.has(p)),
    ).toHaveLength(2);
    expect(pendingNow()).toBe(1);
    expectTwoDraws(frame());
  });
});

describe("pausing while the tab is hidden", () => {
  it("requests no frame while hidden at mount, and resumes once, not twice", () => {
    env.hidden = true;
    mount();
    noLoop();
    visibility(false);
    visibility(false);
    expect(pendingNow()).toBe(1);
    expectTwoDraws(frame());
    expect(pendingNow()).toBe(1);
  });

  it("stops asking once hidden later, and resumes once, not twice", () => {
    mount();
    step(16);
    visibility(true);
    const asked = requestedNow();
    run(200);
    expect([requestedNow(), pendingNow()]).toEqual([asked, 0]);
    visibility(false);
    visibility(false);
    expect(pendingNow()).toBe(1);
    step(16);
    expect(pendingNow()).toBe(1);
  });
});

describe("losing and regaining the graphics context", () => {
  it("lost: default prevented, no frame requested, the still drawn and sized", () => {
    mount();
    step(16);
    expect(stillShown()).toBe(false);
    const event = lose();
    expect(event.defaultPrevented).toBe(true);
    const asked = requestedNow();
    run(200);
    expect([requestedNow(), pendingNow()]).toEqual([asked, 0]);
    expect(stillDraws()).toBeGreaterThan(0);
    expect(stillShown()).toBe(true);
    expectStillSized();
    expect(wellFormed()).toEqual(CLEAN);
  });

  it("restored: new programs and buffers, the loop running, the still gone, nothing stale used", () => {
    mount();
    step(16);
    const state = glStateOf(glCanvas());
    const buffers = state.of("buffer").length;
    lose();
    restore();
    expect([created(), linked()]).toEqual([4, 4]);
    expect([pendingNow(), stillShown()]).toEqual([1, false]);
    expectTwoDraws(frame());
    expect(state.of("buffer").filter((b) => b.epoch === 1).length).toBeGreaterThanOrEqual(buffers);
    expect(state.uploads.filter((epoch) => epoch === 1).length).toBeGreaterThanOrEqual(
      buffers > 0 ? 1 : 0,
    );
    expect(wellFormed()).toEqual(CLEAN);
  });

  it("a restore while hidden starts nothing until the tab is back", () => {
    mount();
    step(16);
    lose();
    visibility(true);
    visibility(false);
    expect(pendingNow()).toBe(0);
    visibility(true);
    restore();
    expect(pendingNow()).toBe(0);
    visibility(false);
    expect([pendingNow(), stillShown()]).toEqual([1, false]);
    expectTwoDraws(frame());
  });
});

describe("where motion, WebGL2 or the shaders are not available", () => {
  it("reduced motion: no loop, one draw, nothing started by a pointer or the tab", () => {
    env.reduced = true;
    mount();
    noLoop();
    expect(draws()).toBe(2);
    expect(wellFormed()).toEqual(CLEAN);
    act(() => {
      window.dispatchEvent(new Event("pointermove"));
    });
    visibility(true);
    visibility(false);
    run(2000);
    expect([requestedNow(), draws()]).toEqual([0, 2]);
  });

  it("no WebGL2: the still, sized, no loop, nothing started by the tab", () => {
    env.webgl2 = false;
    mount();
    visibility(true);
    visibility(false);
    run(2000);
    expect([states().length, requestedNow(), pendingNow()]).toEqual([0, 0, 0]);
    expect([stillDraws() > 0, stillShown()]).toEqual([true, true]);
    expectStillSized();
  });

  it.each(["failCompile", "failLink"] as const)("%s: the still, no loop, no exception", (mode) => {
    env[mode] = true;
    mount();
    run(500);
    noLoop();
    expect([stillDraws() > 0, stillShown()]).toEqual([true, true]);
    expectStillSized();
  });
});

describe("the window changes size", () => {
  it("moving: the canvas follows the ratio rule and one frame stays pending, nothing stale", () => {
    mount();
    step(16);
    resize(1280, 720);
    run(500);
    near(glCanvas().width, 2560);
    near(glCanvas().height, 1440);
    expect(pendingNow()).toBe(1);
    expectTwoDraws(frame());
    expect(wellFormed()).toEqual(CLEAN);
  });

  it("reduced motion: drawn again, no frame requested", () => {
    env.reduced = true;
    mount();
    resize(1280, 720);
    run(500);
    expect(draws()).toBe(4);
    expect([requestedNow(), pendingNow()]).toEqual([0, 0]);
    expect(wellFormed()).toEqual(CLEAN);
  });

  it("the still: drawn again at the new shape, no frame requested", () => {
    mount();
    step(16);
    lose();
    const before = stillDraws();
    const asked = requestedNow();
    resize(1280, 720);
    run(500);
    expect(stillDraws()).toBeGreaterThan(before);
    expectStillSized();
    expect([requestedNow(), pendingNow()]).toEqual([asked, 0]);
    expect(wellFormed()).toEqual(CLEAN);
  });
});

describe("unmounting", () => {
  it.each([false, true])("leaves no frame, listener or draw behind (sweeping %s)", (sweeping) => {
    const { onSwept, sweep, unmount } = mount();
    step(16);
    if (sweeping) {
      sweep();
      run(300);
    }
    expect(liveListeners().length).toBeGreaterThan(0);
    unmount();
    const [gl, still] = [draws(), stillDraws()];
    expect(pendingNow()).toBe(0);
    expect(liveListeners()).toEqual([]);
    run(2000);
    expect([draws(), stillDraws(), onSwept.mock.calls.length]).toEqual([gl, still, 0]);
  });
});
