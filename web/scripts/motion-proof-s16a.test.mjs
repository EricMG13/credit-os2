import assert from "node:assert/strict";
import { test } from "node:test";
import { checkFadeTiming } from "./motion-proof-s16a.mjs";

// Each row is [frame timestamp, time its callback ran, incoming opacity, outgoing opacity].
function trace(starts, rows, duration = 200) {
  return rows.map(([time, now, incoming, outgoing], index) => ({
    time,
    now,
    incoming,
    outgoing,
    fades:
      index === rows.length - 1
        ? []
        : starts.map((start, layer) => ({
            layer: ["incoming", "outgoing"][layer],
            start,
            duration,
          })),
  }));
}

// Recorded in Chrome 158 with an 8x CPU throttle. The browser stamped the first frame before the
// React commit that delayed its callback, so the fade starts after that frame's own timestamp.
const firstLoad = trace(
  [224.5],
  [
    [0, 276.5, 0, null],
    [283.3, 302.5, 0.679, null],
    [300, 306.9, 0.781, null],
    [316.7, 345.7, 0.852, null],
    [333.3, 352, 0.903, null],
    [349.9, 354.2, 0.94, null],
    [366.6, 368.7, 0.966, null],
    [383.3, 386.8, 0.984, null],
    [400, 404.1, 0.995, null],
    [416.7, 418.9, 0.999, null],
    [433.3, 439, 1, null],
  ],
);
const filtered = trace(
  [42.9, 42.9],
  [
    [0, 72, 0, 1],
    [66.7, 86.6, 0.231, 0.769],
    [100, 101.8, 0.667, 0.333],
    [116.7, 119.9, 0.772, 0.228],
    [133.3, 136.9, 0.845, 0.155],
    [150, 154.1, 0.898, 0.102],
    [166.7, 170.3, 0.937, 0.063],
    [183.3, 187.2, 0.964, 0.036],
    [200.1, 203.2, 0.982, 0.018],
    [216.7, 220.7, 0.994, 0.006],
    [233.4, 235.9, 0.999, 0.001],
    [250, 260.8, 1, null],
  ],
);

// Frames at the given times, the last one complete. Each callback runs 5 ms after its timestamp.
function sampled(times, { start = 0, duration = 200 } = {}) {
  const last = times.length - 1;
  return trace(
    [start],
    times.map((time, i) => [time, time + 5, i === last ? 1 : i / times.length, null]),
    duration,
  );
}
const steady = (end) => [0, 50, 100, 150, end];
const within = /one 200 ms effect within frame resolution/u;
const commit = /each layer's only fade starts with the commit/u;

test("a 200 ms fade passes when a slow commit delays the first frame's callback", () => {
  checkFadeTiming(firstLoad, 1, -10);
  checkFadeTiming(filtered, 2, -10);
});

test("a 200 ms fade passes when frames drop before it completes", () => {
  checkFadeTiming(sampled([0, 50, 133, 200]), 1);
  checkFadeTiming(sampled([0, 17, 217]), 1);
});

test("the layers must be gone 160 to 240 ms after the fade starts, whatever frames drop", () => {
  for (const end of [160, 240]) checkFadeTiming(sampled(steady(end)), 1);
  for (const end of [159, 241, 300, 5000])
    assert.throws(() => checkFadeTiming(sampled(steady(end)), 1), within, `${end} ms`);
  assert.throws(() => checkFadeTiming(sampled([0, 50, 100, 183, 5000]), 1), within);
});

test("an outgoing layer that stays after the incoming one is opaque fails", () => {
  const rows = [0, 100, 199, 217, 300].map((time) => [
    time,
    time + 5,
    Math.min(1, time / 200),
    time === 300 ? null : Math.max(0, 1 - time / 200),
  ]);
  assert.throws(() => checkFadeTiming(trace([0, 0], rows), 2), within);
});

test("a fade that declares another length fails", () => {
  for (const duration of [100, 199, 201, 400, Infinity])
    assert.throws(
      () => checkFadeTiming(sampled(steady(200), { duration }), 1),
      /every fade is 200 ms long/u,
      `${duration} ms`,
    );
});

test("a fade that starts after the first frame's callback fails", () => {
  assert.throws(() => checkFadeTiming(sampled([0, 50, 300], { start: 100 }), 1), commit);
  assert.throws(() => checkFadeTiming(sampled(steady(200), { start: null }), 1), commit);
});

test("a fade that starts before the commit fails", () => {
  const times = [1000, 1017, 1033, 1050];
  assert.throws(() => checkFadeTiming(sampled(times, { start: 850 }), 1), commit);
  // The last frame without the stories ran at 980 ms.
  const early = sampled([1000, 1100, 1170], { start: 970 });
  assert.throws(() => checkFadeTiming(early, 1, 980), commit);
  checkFadeTiming(early, 1, 960);
});

test("a missing fade fails, even if the other layer has two", () => {
  const still = sampled(steady(200)).map((frame) => ({ ...frame, fades: [] }));
  assert.throws(() => checkFadeTiming(still, 1), commit);
  assert.throws(() => checkFadeTiming(firstLoad, 2, -10), commit);
  const doubled = filtered.map((frame) => ({
    ...frame,
    fades: frame.fades.map((fade) => ({ ...fade, layer: "incoming" })),
  }));
  assert.throws(() => checkFadeTiming(doubled, 2, -10), commit);
});

test("an instant or unfinished fade fails", () => {
  const alone = /reaches full opacity on its own/u;
  assert.throws(() => checkFadeTiming(sampled([0]), 1), alone);
  assert.throws(() => checkFadeTiming(sampled(steady(200)).slice(0, -1), 1), alone);
});

test("a failure reports the first, complete and intermediate frame times", () => {
  assert.throws(
    () => checkFadeTiming(sampled(steady(300)), 1),
    ({ message }) =>
      /"first":0,"complete":300,"difference":300,"sinceStart":\[300\],"frames":\[/u.test(message),
  );
});
