// Answer key for plan row KW2.3 (the slow-machine step-down) and the 1.1 s sweep into the Workspace.
import { describe, expect, it } from "vitest";
import {
  created,
  env,
  expectStillSized,
  glCanvas,
  lose,
  near,
  pendingNow,
  requestedNow,
  restore,
  run,
  settle,
  step,
  stillDraws,
  stillShown,
  installDoubles,
  visibility,
  wellFormed,
} from "./canvasDouble";
import { mount } from "./mount";

installDoubles();
const FULL = 1440 * 1.757;
const slow = (frames: number, ms = 50) => {
  run(frames * ms, ms);
};
const unchanged = () => {
  near(glCanvas().width, FULL);
  expect([pendingNow(), stillShown()]).toEqual([1, false]);
};

describe("the slow-machine step-down", () => {
  it("ninety frames averaging over 40 ms: ratio 1; ninety more: still, no loop", () => {
    mount();
    slow(91);
    near(glCanvas().width, 1440, 1);
    near(glCanvas().height, 900, 1);
    expect([pendingNow(), stillShown()]).toEqual([1, false]);
    slow(91);
    expect([pendingNow(), stillShown()]).toEqual([0, true]);
    expect(stillDraws()).toBeGreaterThan(0);
    expectStillSized();
    expect(wellFormed()).toEqual([0, 0, 0]);
  });

  it("frames that alternate 20 and 70 ms average 45 ms and step down", () => {
    mount();
    for (let i = 0; i < 92; i += 1) step(i % 2 ? 70 : 20);
    near(glCanvas().width, 1440, 1);
  });

  it.each([
    [
      "eighty-nine slow frames",
      () => {
        slow(89);
      },
    ],
    [
      "many fast frames",
      () => {
        run(16 * 400);
      },
    ],
    [
      "two hundred frames of 35 ms",
      () => {
        slow(200, 35);
      },
    ],
    [
      "fifty slow, a hundred fast, fifty slow",
      () => {
        slow(50);
        run(16 * 100);
        slow(50);
      },
    ],
  ])("%s change nothing", (_name, frames) => {
    mount();
    frames();
    unchanged();
  });

  it("ninety returns from a hidden minute, one 16 ms frame each, change nothing", () => {
    mount();
    step(16);
    for (let i = 0; i < 90; i += 1) {
      visibility(true);
      settle(60_000);
      visibility(false);
      step(16);
    }
    unchanged();
  });

  it("a visible context loss of 3 s, then a restore, on 16.7 ms frames, changes nothing", () => {
    mount();
    run(16.7 * 90, 16.7);
    lose();
    settle(3000);
    restore();
    run(16.7 * 200, 16.7);
    unchanged();
  });
});

describe("the sweep into the Workspace", () => {
  it("is not called before it is asked for", () => {
    const { onSwept } = mount();
    run(3000);
    expect(onSwept).not.toHaveBeenCalled();
  });

  it("is called not before 1,100 ms and once, with one frame pending and no new programs", () => {
    const { onSwept, sweep } = mount();
    run(300);
    sweep();
    run(1050);
    step(49);
    expect(onSwept).not.toHaveBeenCalled();
    expect([pendingNow(), created()]).toEqual([1, 2]);
    step(1);
    run(100);
    expect(onSwept).toHaveBeenCalledTimes(1);
    run(3000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it.each([
    [
      "reduced motion",
      () => {
        env.reduced = true;
      },
      () => undefined,
    ],
    [
      "no WebGL2",
      () => {
        env.webgl2 = false;
      },
      () => undefined,
    ],
    [
      "a shader that does not compile",
      () => {
        env.failCompile = true;
      },
      () => undefined,
    ],
    [
      "a program that does not link",
      () => {
        env.failLink = true;
      },
      () => undefined,
    ],
    [
      "an already-still field",
      () => undefined,
      () => {
        slow(182);
      },
    ],
    [
      "a context already lost",
      () => undefined,
      () => {
        lose();
      },
    ],
  ])("is called at once, requesting no frame, under %s", (_name, before, after) => {
    before();
    const { onSwept, sweep } = mount();
    run(100);
    after();
    const asked = requestedNow();
    sweep();
    settle(0);
    expect(onSwept).toHaveBeenCalledTimes(1);
    expect([requestedNow(), pendingNow()]).toEqual([asked, 0]);
    run(3000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it("is called once when the step-down to still comes part-way through", () => {
    const { onSwept, sweep } = mount();
    slow(175);
    sweep();
    run(1500, 50);
    expect([stillShown(), pendingNow(), onSwept.mock.calls.length]).toEqual([true, 0, 1]);
    run(3000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it("is called once when the context is lost part-way, and not again when it returns", () => {
    const { onSwept, sweep } = mount();
    sweep();
    run(300);
    lose();
    run(900);
    expect(onSwept).toHaveBeenCalledTimes(1);
    restore();
    visibility(true);
    visibility(false);
    run(3000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it("is called once when the tab is hidden part-way, asking for no frame, and not again on return", () => {
    const { onSwept, sweep } = mount();
    sweep();
    run(300);
    visibility(true);
    const asked = requestedNow();
    run(1500);
    expect([onSwept.mock.calls.length, requestedNow(), pendingNow()]).toEqual([1, asked, 0]);
    visibility(false);
    run(3000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it("is called once when the tab was already hidden at mount", () => {
    env.hidden = true;
    const { onSwept, sweep } = mount();
    sweep();
    run(1500);
    expect([onSwept.mock.calls.length, requestedNow()]).toEqual([1, 0]);
  });
});
