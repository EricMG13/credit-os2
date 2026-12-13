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
    fades: index === rows.length - 1 ? [] : starts.map((start) => ({ start, duration })),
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

// A 60 Hz trace of a fade that starts at 0 ms and is removed on the first frame after it ends.
function steady(length, { start = 0, duration = length, now = 5 } = {}) {
  const rows = [];
  for (let time = 0; time - start < length; time += 1000 / 60)
    rows.push([time, time + now, Math.max(0, (time - start) / length), null]);
  const end = rows.length * (1000 / 60);
  return trace([start], [...rows, [end, end + now, 1, null]], duration);
}

test("a 200 ms fade passes when a slow commit delays the first frame's callback", () => {
  checkFadeTiming(firstLoad, 1);
  checkFadeTiming(filtered, 2);
});

test("a 200 ms fade passes when the machine drops the frames around its end", () => {
  const dropped = steady(200).filter(({ time }) => time < 190 || time > 210);
  checkFadeTiming([...dropped.slice(0, -1), { ...dropped.at(-1), time: 283 }], 1);
});

test("a fade of the wrong length fails", () => {
  for (const length of [100, 150, 250, 300, 400])
    assert.throws(() => checkFadeTiming(steady(length), 1), /200 ms/u, `${length} ms`);
});

test("a fade that overruns or stops short of its declared 200 ms fails", () => {
  for (const length of [100, 150, 250, 300])
    assert.throws(
      () => checkFadeTiming(steady(length, { duration: 200 }), 1),
      /one 200 ms effect within frame resolution/u,
      `${length} ms`,
    );
});

test("a fade that starts after the first frame fails", () => {
  const late = steady(200, { start: 100 });
  assert.throws(() => checkFadeTiming(late, 1), /starts with the commit/u);
});

test("a missing fade fails", () => {
  const still = steady(200).map((frame) => ({ ...frame, fades: [] }));
  assert.throws(() => checkFadeTiming(still, 1), /starts with the commit/u);
  assert.throws(() => checkFadeTiming(firstLoad, 2), /starts with the commit/u);
});

test("a failure reports the first, complete and intermediate frame times", () => {
  assert.throws(
    () => checkFadeTiming(steady(300), 1),
    ({ message }) => /"first":0,"complete":3\d\d.*"difference":3\d\d.*"frames":\[/u.test(message),
  );
});
