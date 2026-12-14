import assert from "node:assert/strict";
import { test } from "node:test";
import * as proof from "./motion-proof-s3a.mjs";

const { checkHeightTiming } = proof;

const fade = (over = {}) => ({
  layer: "panel",
  createdAt: 50,
  start: 50,
  duration: 200,
  delay: 0,
  endDelay: 0,
  iterations: 1,
  playbackRate: 1,
  ...over,
});

// A closed panel opening to 100 px. Callbacks run `lag` ms after their frame timestamp, every `step`
// ms, ending on the finish frame. Heights rise evenly; the last frame is the finished one.
function trace({
  clicked = 0,
  finish = 250,
  step = 10,
  count = 20,
  lag = 3,
  firstNow,
  fades = [fade()],
  heights,
  fadesOn = () => true,
} = {}) {
  const frames = Array.from({ length: count }, (_, i) => {
    const time = finish - step * (count - 1 - i);
    return {
      time,
      now: i === 0 && firstNow !== undefined ? firstNow : time + lag,
      height: heights ? heights[i] : (i / (count - 1)) * 100,
      fades: fadesOn(i) ? fades : [],
    };
  });
  return { clicked, frames, before: 0, after: 100 };
}
const median = (values) => values.sort((a, b) => a - b)[Math.floor(values.length / 2)];
const message = /Height must ease over the 200 ms envelope/u;
const begins = /The panel animation must start with the click/u;
const long = /Every panel animation must be 200 ms long/u;
const eases = /Height must ease through intermediate values/u;
const failing = (input, pattern, why) =>
  assert.throws(() => checkHeightTiming(input), pattern, why);

test("a correct animation passes though the click-to-frame time reads 262 ms at 4x slowdown", () => {
  // Recorded: the animation began 49 ms after the click, and the finish callback ran at 262 ms.
  const step = 16.7;
  const input = trace({
    finish: 250,
    step,
    count: 14,
    lag: 12,
    firstNow: 57,
    fades: [fade({ start: 49, createdAt: 54 })],
  });
  checkHeightTiming(input);
  const { frames, clicked } = input;
  const interval = median(frames.slice(1).map(({ now }, i) => now - frames[i].now));
  const finish = frames.at(-1);
  assert.equal(finish.time, 250);
  assert.equal(finish.now, 262);
  // The old rule measured from the click and read the callback time, so it rejected this trace.
  assert.ok(Math.abs(finish.now - clicked - 200) > 3 * interval);
});

test("the finish frame must fall 170 to 230 ms after the animation starts at 10 ms frames", () => {
  for (const finish of [220, 280]) checkHeightTiming(trace({ finish, count: 14 }));
  for (const finish of [219, 281]) failing(trace({ finish, count: 14 }), message, `${finish}`);
});

test("every panel animation on the first frame must start in the window of the click", () => {
  const bad = (over, why, input = {}) =>
    failing(trace({ ...input, fades: [fade(over)] }), begins, why);
  failing(trace({ fades: [] }), begins, "no fade at all");
  failing(trace({ fadesOn: (i) => i > 0 }), begins, "fade only from a later frame");
  bad({ start: 50 }, "starts before the click", { clicked: 55 });
  bad({ start: 70, createdAt: 70 }, "starts after the first callback", {
    firstNow: 63,
    finish: 270,
  });
  bad({ createdAt: 9 }, "created 41 ms from the start");
  bad({ createdAt: 91 }, "created 41 ms after the start", { firstNow: 95 });
  bad({ start: null }, "null start");
  bad({ createdAt: null }, "null createdAt");
  bad({ createdAt: undefined }, "undefined createdAt");
  failing(
    trace({ clicked: 45, fades: [fade(), fade({ start: 40, createdAt: 40 })] }),
    begins,
    "one of two",
  );
  checkHeightTiming(trace({ fades: [fade({ createdAt: 10 })] }));
});

test("a panel animation that is not one 200 ms iteration at normal speed fails on any frame", () => {
  const cases = [
    { delay: 50 },
    { delay: -50 },
    { endDelay: 300 },
    { endDelay: -35 },
    { duration: 100, iterations: 2 },
    { playbackRate: 0.5 },
    { duration: 100 },
    { duration: 250 },
    { duration: null },
  ];
  for (const over of cases) {
    failing(trace({ fades: [fade(over)] }), long, JSON.stringify(over));
    failing(trace({ fadesOn: (i) => i > 0 && i < 5, fades: [fade(over)] }), begins, "later only");
    const late = trace();
    late.frames[10].fades = [fade(over)];
    failing(late, long, `later ${JSON.stringify(over)}`);
  }
});

test("the height must ease through two intermediate values and reach its final value", () => {
  const jump = Array.from({ length: 20 }, (_, i) => (i === 0 ? 0 : 100));
  failing(trace({ heights: jump }), eases, "jumps");
  const once = jump.map((height, i) => (i === 1 ? 40 : height));
  failing(trace({ heights: once }), eases, "one intermediate");
  const never = Array.from({ length: 20 }, (_, i) => 5 + i * 4);
  failing(trace({ heights: never }), message, "never finishes");
});

test("a failure reports the numbers it measured", () => {
  for (const [input, pattern] of [
    [trace({ finish: 300 }), message],
    [trace({ fades: [] }), begins],
    [trace({ fades: [fade({ delay: 50 })] }), long],
  ])
    assert.throws(
      () => checkHeightTiming(input),
      ({ message }) =>
        pattern.test(message) &&
        /"clicked":0,"limit":30,"sinceStart":\[/u.test(message) &&
        /"time":\d+,"now":\d+,"height":/u.test(message) &&
        /"fades":\[/u.test(message),
    );
});
