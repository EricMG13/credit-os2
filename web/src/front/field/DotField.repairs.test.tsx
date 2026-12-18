// Repairs to the dot field's life cycle, each from a reproduced failure.
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import * as double from "./canvasDouble";
import { DotField } from "./DotField";
import { mount } from "./mount";

double.installDoubles();
const FULL = 1440 * 1.757;
const frames = (count: number, ms: number) => {
  double.run(count * ms, ms);
};

describe("giving the picture up", () => {
  it("frees the programs and buffers of the drawing when the field goes still", () => {
    mount();
    frames(182, 50);
    expect(double.stillShown()).toBe(true);
    for (const kind of ["program", "buffer", "vertexArray"]) {
      const state = double.states()[0];
      expect(state?.of(kind).filter((o) => !state.deleted.has(o))).toEqual([]);
    }
  });

  it("stays still when a context returns after the field was given up as slow", () => {
    mount();
    frames(182, 50);
    const made = double.created();
    double.lose();
    double.restore();
    double.run(500);
    expect([double.created(), double.pendingNow(), double.stillShown()]).toEqual([made, 0, true]);
  });
});

describe("the speed check", () => {
  it("does not count the time a lost context was away as one slow frame", () => {
    mount();
    double.step(16);
    double.lose();
    double.settle(3000);
    double.restore();
    frames(100, 16);
    double.near(double.glCanvas().width, FULL);
    expect([double.pendingNow(), double.stillShown()]).toEqual([1, false]);
  });

  it("steps down on any 90 frames in a row: 45 fast, then 90 slow", () => {
    mount();
    frames(46, 16);
    frames(91, 50);
    double.near(double.glCanvas().width, 1440, 1);
  });
});

describe("a sweep that gets no frames", () => {
  it("ends by a timer a little after 1.1 s, once, and not before 1.1 s", () => {
    const { onSwept, sweep } = mount();
    sweep();
    double.settle(1099);
    expect(onSwept).not.toHaveBeenCalled();
    double.settle(400);
    expect(onSwept).toHaveBeenCalledTimes(1);
    double.settle(5000);
    expect(onSwept).toHaveBeenCalledTimes(1);
  });

  it("leaves no timer behind when the field stops first", () => {
    const { onSwept, sweep, unmount } = mount();
    sweep();
    unmount();
    double.settle(5000);
    expect(onSwept).not.toHaveBeenCalled();
  });
});

it("stops frame requests while paused, resumes once, and skips a paused sign-in sweep", () => {
  const onSwept = vi.fn();
  const field = (paused: boolean, sweeping = false) => (
    <DotField paused={paused} sweeping={sweeping} onSwept={onSwept} />
  );
  const { rerender } = render(field(false));
  expect(double.pendingNow()).toBe(1);

  rerender(field(true));
  const requested = double.requestedNow();
  double.run(2200);
  expect([double.pendingNow(), double.requestedNow()]).toEqual([0, requested]);

  rerender(field(false));
  double.step(16);
  expect(double.pendingNow()).toBe(1);

  rerender(field(true, true));
  expect(double.pendingNow()).toBe(0);
  expect(onSwept).toHaveBeenCalledTimes(1);
});

describe("the canvas size", () => {
  it("never holds more than 4,000,000 pixels: 1600 x 1001 at a device ratio of 2", () => {
    Object.assign(double.env, { width: 1600, height: 1001, ratio: 2 });
    mount();
    const canvas = double.glCanvas();
    expect(canvas.width * canvas.height).toBeLessThanOrEqual(4_000_000);
  });
});
