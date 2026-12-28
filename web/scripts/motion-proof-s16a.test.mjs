import assert from "node:assert/strict";
import { test } from "node:test";
import * as proof from "./motion-proof-s16a.mjs";

const { checkFadeTiming } = proof;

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

// Fades read through the real extraction from small fake nodes and animations.
const animation = ({
  start = 0,
  created = start,
  duration = 200,
  delay = 0,
  endDelay = 0,
  ...rest
} = {}) => ({
  created,
  startTime: start,
  playbackRate: 1,
  effect: { getComputedTiming: () => ({ duration, delay, endDelay, iterations: 1, ...rest }) },
  ...("playbackRate" in rest ? { playbackRate: rest.playbackRate } : {}),
});
const read = (incoming, outgoing = []) =>
  proof.readLayerFades(
    { incoming: { getAnimations: () => incoming }, outgoing: { getAnimations: () => outgoing } },
    (item) => item.created ?? null,
  );
// The first frame's callback ran at 300 ms; fades exist on every frame but the complete one.
function framed(fades, times = steady(200)) {
  const last = times.length - 1;
  return times.map((time, i) => ({
    time,
    now: i === 0 ? 300 : time + 5,
    incoming: i === last ? 1 : i / times.length,
    outgoing: null,
    fades: i === last ? [] : fades,
  }));
}
const long = /every fade is 200 ms long/u;
const failing = (frames, pattern, why, layers = 1, before) =>
  assert.throws(() => checkFadeTiming(frames, layers, before), pattern, why);

test("installFadeClock stamps the time before the real animate, keeping this, arguments and result", () => {
  let t = 100;
  const made = { id: 1 };
  const proto = {
    animate(...args) {
      t += 7;
      this.seen = args;
      return made;
    },
  };
  const createdAt = proof.installFadeClock(proto, { now: () => t });
  const el = Object.create(proto);
  assert.equal(el.animate("a", "b"), made);
  assert.deepEqual(el.seen, ["a", "b"]);
  assert.equal(createdAt(made), 100);
  assert.equal(createdAt({}), null);
});

test("readLayerFades keeps every raw field and turns an absent one into null", () => {
  const raw = animation({ start: 5, created: 6, delay: 1, endDelay: 2, iterations: 3 });
  assert.deepEqual(read([raw], [{ ...raw, effect: null, startTime: null, created: undefined }]), [
    {
      layer: "incoming",
      createdAt: 6,
      start: 5,
      duration: 200,
      delay: 1,
      endDelay: 2,
      iterations: 3,
      playbackRate: 1,
    },
    {
      layer: "outgoing",
      createdAt: null,
      start: null,
      duration: null,
      delay: null,
      endDelay: null,
      iterations: null,
      playbackRate: 1,
    },
  ]);
});

test("a fade created 11 ms after the 8x commit anchor passes", () => {
  const at = (start, created, fade) =>
    firstLoad.map((frame, i, all) => ({
      ...frame,
      fades: i === all.length - 1 ? [] : fade(start, created),
    }));
  checkFadeTiming(
    at(224.5, 235.7, (start, created) => read([animation({ start, created })])),
    1,
    -10,
  );
  failing(
    at(124.5, 225, (start, created) => read([animation({ start, created })])),
    commit,
    "100 ms seek",
    1,
    -10,
  );
});

test("the creation and start times must agree to 40 ms and sit between the commit and the first callback", () => {
  const pass = (start, created) =>
    checkFadeTiming(framed(read([animation({ start, created })])), 1);
  pass(0, 40);
  pass(40, 0);
  for (const [start, created] of [
    [0, 41],
    [41, 0],
    [0, -20],
    [-20, -20],
    [0, 301],
    [301, 0],
    [0, null],
    [null, 0],
  ])
    failing(framed(read([animation({ start, created })])), commit, `${start} ${created}`);
});

test("the 160 to 240 ms limit also runs from the animate() call", () => {
  // Each is within the limit from the fade's start, and outside it from its creation.
  for (const [start, created, end] of [
    [30, 0, 250],
    [0, 30, 180],
  ])
    failing(framed(read([animation({ start, created })]), steady(end)), within, `${end} ms`);
});

test("a fade that is not one 200 ms iteration at normal speed fails", () => {
  const cases = [
    { delay: 50 },
    { delay: -50 },
    { endDelay: 300 },
    { endDelay: -35 },
    { duration: 100, iterations: 2 },
    { iterations: 3 },
    { iterations: 0 },
    { iterations: Infinity },
    { playbackRate: 0.25 },
    { playbackRate: 0.5 },
    { playbackRate: 2 },
    { playbackRate: 0 },
    { playbackRate: -1 },
    { duration: 400, playbackRate: 2 },
    { delay: 100, playbackRate: 2 },
    ...[100, 199, 201, 400, Infinity, "auto"].map((duration) => ({ duration })),
  ];
  for (const fade of cases) failing(framed(read([animation(fade)])), long, JSON.stringify(fade));
  failing(framed(read([{ ...animation(), effect: null }])), long, "no effect");
});

test("a recorded fade with any field null fails, and a missing optional field takes its default", () => {
  const record = {
    layer: "incoming",
    createdAt: 0,
    start: 0,
    duration: 200,
    delay: 0,
    endDelay: 0,
    iterations: 1,
    playbackRate: 1,
  };
  checkFadeTiming(framed([record]), 1);
  for (const field of [
    "createdAt",
    "start",
    "duration",
    "delay",
    "endDelay",
    "iterations",
    "playbackRate",
  ])
    failing(
      framed([{ ...record, [field]: null }]),
      field === "createdAt" || field === "start" ? commit : long,
      field,
    );
  checkFadeTiming(framed([{ start: 0, duration: 200 }]), 1);
  failing(framed([{ start: 0, duration: 200, delay: 50 }]), long, "default delay");
});
