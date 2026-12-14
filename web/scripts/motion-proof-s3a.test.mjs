import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";
import * as proof from "./motion-proof-s3a.mjs";

const { checkHeightTiming, installFadeClock, readFades } = proof;

// The panel's easing, cubic-bezier(0.2, 0, 0, 1), read from a fine table so the answer key does not
// share the checker's solver.
const curve = (() => {
  const x = [];
  const y = [];
  for (let i = 0; i <= 20000; i += 1) {
    const t = i / 20000;
    const u = 1 - t;
    x.push(3 * 0.2 * u * u * t + t ** 3);
    y.push(3 * u * t * t + t ** 3);
  }
  return (at) => {
    if (at <= 0) return 0;
    if (at >= 1) return 1;
    let low = 0;
    let high = x.length - 1;
    while (high - low > 1) {
      const mid = (low + high) >> 1;
      if (x[mid] <= at) low = mid;
      else high = mid;
    }
    return y[low] + ((y[high] - y[low]) * (at - x[low])) / (x[high] - x[low]);
  };
})();

const fade = (over = {}) => ({
  property: "opacity",
  createdAt: 50.5,
  start: 50,
  duration: 200,
  delay: 0,
  endDelay: 0,
  iterations: 1,
  playbackRate: 1,
  ...over,
});

// A panel opening (0 to 100 px) or closing (100 to 0). Frame 0 is the first callback after the
// animation starts at `start`; callbacks run `lags[i]` ms after their frame time; each height is read
// one frame late, as in the browser. `shape(ms since base)` is the progress the height follows.
function build({
  open = true,
  clicked = 0,
  base = 50,
  start = base,
  createdAt = start + 0.5,
  step = 16.7,
  count = 30,
  lags = [3],
  shape = (t) => curve(t / 200),
  fadesAt,
} = {}) {
  const pair = (over) =>
    ["opacity", "filter"].map((property) => fade({ property, start, createdAt, ...over }));
  const frames = Array.from({ length: count }, (_, i) => {
    const time = base + 2 + i * step;
    const progress = shape(Math.max(0, time - step - base));
    return {
      time,
      now: time + lags[i % lags.length],
      height: 100 * (open ? progress : 1 - progress),
      fades: fadesAt ? fadesAt(i, time, pair) : time - base < 200 ? pair() : [],
    };
  });
  return { clicked, frames, before: open ? 0 : 100, after: open ? 100 : 0 };
}

const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
const gaps = (frames, key) => frames.slice(1).map((frame, i) => frame[key] - frames[i][key]);
const finishOf = ({ frames, before, after }) => {
  const low = Math.min(before, after);
  const high = Math.max(before, after);
  const last = frames.findLastIndex(({ height }) => height > low + 0.5 && height < high - 0.5);
  return frames[last + 1];
};

const eases = /Height must ease through intermediate values/u;
const begins = /The panel's opacity fade must start with the click/u;
const beginsAll = /Every panel animation must start with the click/u;
const long = /Every panel animation must be 200 ms long/u;
const runs = /The opacity fade must run to its end/u;
const envelope = /Height must ease over the 200 ms envelope/u;
const follows = /Height must follow the panel's easing/u;
const failing = (input, pattern, why) =>
  assert.throws(() => checkHeightTiming(input), pattern, why);

// Recorded at 4x CPU slowdown on the correct panel: fades are [property, start, createdAt] and each
// frame is [time, now, height, fade count].
const recorded = {
  opening: {
    clicked: 0,
    before: 0,
    after: 209.5,
    fades: [
      ["opacity", 33, 33.6],
      ["filter", 33, 33.8],
    ],
    frames: [
      [-10.7, 35.1, 0, 2],
      [39.2, 63.2, 2.6, 2],
      [56, 79.7, 77.1, 2],
      [72.6, 97.4, 123.2, 2],
      [89.3, 114.2, 151.2, 2],
      [105.9, 131.5, 170, 2],
      [122.6, 149, 183.2, 2],
      [139.2, 164.8, 193.3, 2],
      [172.6, 180.4, 199.6, 2],
      [189.2, 195.5, 203.9, 2],
      [206, 210.5, 206.8, 2],
      [222.6, 224.2, 208.6, 2],
      [239.3, 242.2, 209.4, 0],
      [255.9, 261.5, 209.5, 0],
      [272.6, 274.9, 209.5, 0],
      [289.2, 290.7, 209.5, 0],
      [305.9, 307, 209.5, 0],
      [322.6, 323.9, 209.5, 0],
      [339.2, 340.9, 209.5, 0],
      [355.9, 356.9, 209.5, 0],
    ],
  },
  closing: {
    clicked: 0,
    before: 241,
    after: 0,
    fades: [
      ["opacity", 43.9, 48],
      ["filter", 43.9, 49.8],
    ],
    frames: [
      [-12.4, 51.4, 241, 2],
      [71, 89.3, 219.3, 2],
      [87.6, 111.7, 104.1, 2],
      [104.3, 134.8, 61.3, 2],
      [137.6, 157.9, 35.9, 2],
      [154.3, 175.1, 19.7, 2],
      [170.9, 192.9, 11.7, 2],
      [187.6, 210.8, 5.9, 2],
      [204.3, 226.5, 2.4, 2],
      [220.9, 244, 0.6, 2],
      [237.6, 261.5, 0, 2],
      [254.3, 277.3, 0, 0],
      [270.9, 300.5, 0, 0],
      [287.6, 309.4, 0, 0],
      [304.3, 317.1, 0, 0],
      [321, 324.6, 0, 0],
      [337.7, 337.8, 0, 0],
      [354.2, 354.8, 0, 0],
      [371, 371.6, 0, 0],
      [387.6, 388.1, 0, 0],
    ],
  },
};
const decode = ({ fades, frames, ...rest }) => ({
  ...rest,
  frames: frames.map(([time, now, height, count]) => ({
    time,
    now,
    height,
    fades: fades
      .slice(0, count)
      .map(([property, start, createdAt]) => fade({ property, start, createdAt })),
  })),
});

test("recorded 4x opening and closing traces pass, and the old click-based rule rejects one", () => {
  const rejected = [];
  for (const [name, trace] of Object.entries(recorded)) {
    const input = decode(trace);
    checkHeightTiming(input);
    const finish = finishOf(input);
    const limit = 3 * median(gaps(input.frames, "now"));
    if (Math.abs(finish.now - input.clicked - 200) > limit) rejected.push(name);
  }
  assert.ok(rejected.length > 0, "the old rule must reject at least one recorded trace");
});

test("a correct opening and closing animation passes", () => {
  for (const open of [true, false]) checkHeightTiming(build({ open }));
});

test("the interval comes from frame times, not callback times", () => {
  // Callbacks run 14, 8 and 2 ms late in turn; the finish is two frames late. The callback gaps
  // (median 10.7 ms) would give a 32 ms limit and reject it; the frame gaps (16.7 ms) accept it.
  const input = build({ lags: [14, 8, 2], shape: (t) => curve((t - 2 * 16.7) / 200) });
  checkHeightTiming(input);
  const late = finishOf(input).time - 50 - 200;
  assert.ok(late > 3 * median(gaps(input.frames, "now")));
  assert.ok(late <= 3 * median(gaps(input.frames, "time")));
});

test("the height must ease through two intermediate values", () => {
  const jump = build({ shape: (t) => (t > 0 ? 1 : 0) });
  failing(jump, eases, "jumps");
  failing(build({ shape: (t) => (t > 16 && t < 34 ? 0.4 : t > 0 ? 1 : 0) }), eases, "once");
});

test("the opacity fade must be the one on frame 0, and only filter does not count", () => {
  const frame0 = (list) => (i, time, pair) =>
    time - 50 < 200 ? (i === 0 ? list(pair) : pair()) : [];
  failing(build({ fadesAt: () => [] }), begins, "no fade");
  failing(build({ fadesAt: (i, t, pair) => (i === 0 ? [] : pair()) }), begins, "later frames only");
  failing(
    build({ fadesAt: frame0((pair) => pair().filter(({ property }) => property === "filter")) }),
    begins,
    "only filter",
  );
  failing(
    build({ fadesAt: frame0((pair) => [pair()[0], pair()[0]]) }),
    begins,
    "two opacity fades",
  );
});

test("every panel animation on every frame must start with the click", () => {
  const bad = (over, why, input = {}) => failing(build({ ...input, ...over }), beginsAll, why);
  // Bounds, one at a time.
  bad({ clicked: 30, base: 30, start: 30, createdAt: 25 }, "created before the click");
  bad({ createdAt: 56 }, "created after the first callback");
  checkHeightTiming(build({ createdAt: 55 }));
  bad({ step: 16, clicked: 100, base: 100, start: 83.9, createdAt: 100 }, "start 1 frame+ early");
  checkHeightTiming(build({ step: 16, clicked: 100, base: 100, start: 84, createdAt: 100 }));
  bad({ start: 56, createdAt: 54 }, "starts after the first callback");
  checkHeightTiming(build({ start: 55, createdAt: 55 }));
  bad({ base: 201 }, "starts 201 ms after the click");
  checkHeightTiming(build({ base: 200 }));
  // |createdAt - start| <= max(40, limit): 40 at 10 ms frames, 48 at 16 ms frames.
  bad({ step: 10, lags: [60], createdAt: 90.5 }, "40.5 ms apart");
  checkHeightTiming(build({ step: 10, lags: [60], createdAt: 90 }));
  bad({ step: 16, lags: [60], createdAt: 98.5 }, "48.5 ms apart");
  checkHeightTiming(build({ step: 16, lags: [60], createdAt: 98 }));
  // A missing time is not masked by the 40 ms window.
  const nulled = (over) => ({
    base: 20,
    fadesAt: (i, time, pair) => (time - 20 < 200 ? pair(over) : []),
  });
  bad(nulled({ start: null }), "null start", {});
  bad(nulled({ createdAt: null }), "null createdAt", {});
  bad(nulled({ createdAt: undefined }), "undefined createdAt", {});
  bad(nulled({ createdAt: Number.NaN }), "NaN createdAt", {});
});

test("a later fade is checked too, and the failure names its frame", () => {
  const later = (make) => ({
    fadesAt: (i, time, pair) => (time - 50 < 200 ? (i >= 10 ? make(pair) : pair()) : []),
  });
  const restart = { start: 200, createdAt: 200.5 };
  // A restart with valid raw timing, beside the original fade.
  const added = later((pair) => [...pair(), fade(restart)]);
  assert.throws(
    () => checkHeightTiming(build(added)),
    (error) => {
      assert.match(error.message, beginsAll);
      assert.match(error.message, /"frame":10/u);
      return true;
    },
  );
  failing(build(later((pair) => pair(restart))), beginsAll, "replaced late");
  // Frame 0 correct, a later fade with bad raw timing.
  failing(build(later((pair) => pair({ duration: 100 }))), long, "later duration");
  failing(build(later((pair) => pair({ delay: 20 }))), long, "later delay");
});

test("a panel animation that is not one 200 ms iteration at normal speed fails on any frame", () => {
  const cases = [
    { delay: 50 },
    { delay: -50 },
    { endDelay: 300 },
    { endDelay: -35 },
    { duration: 200, iterations: 2 },
    { duration: 100, iterations: 2 },
    { playbackRate: 0.5 },
    { duration: 100 },
    { duration: 250 },
    { duration: null },
  ];
  for (const over of cases) {
    failing(
      build({ fadesAt: (i, time, pair) => (time - 50 < 200 ? pair(over) : []) }),
      long,
      JSON.stringify(over),
    );
    const later = build();
    later.frames[10].fades = later.frames[10].fades.map((item) => ({ ...item, ...over }));
    failing(later, long, `later ${JSON.stringify(over)}`);
  }
});

test("the opacity fade must run to the end of the envelope", () => {
  failing(
    build({ fadesAt: (i, time, pair) => (time - 50 < 100 ? pair() : []) }),
    runs,
    "cancelled at 100 ms",
  );
});

test("the height must ease over the 200 ms envelope for every fade", () => {
  // The filter fade starts 65 ms before the opacity fade; the opacity fade alone is on time.
  const filterAt = (start) => ({
    step: 16,
    fadesAt: (i, time, pair) =>
      time - 50 < 200 ? [pair()[0], fade({ property: "filter", start, createdAt: 0.5 })] : [],
  });
  const input = build(filterAt(0));
  const finish = finishOf(input).time;
  // A finish at exactly the limit (48 ms) passes; just over fails. start - clicked >= -interval.
  checkHeightTiming(build(filterAt(finish - 200 - 48)));
  failing(build(filterAt(finish - 200 - 48.1)), envelope, "48.1 ms");
  failing(build({ shape: (t) => 0.5 * curve(t / 200) }), envelope, "never reaches the target");
});

test("the height must follow the panel's easing, opening and closing", () => {
  const flat = (t) => curve(t / 200);
  const cases = [
    ["delay 100 and duration 100", (t) => curve((t - 100) / 100), follows],
    ["delay 50 and duration 150", (t) => curve((t - 50) / 150), follows],
    ["front loaded, done on time", (t) => 0.9 * curve(t / 50) + 0.1 * flat(t), follows],
    ["delay 50", (t) => curve((t - 50) / 200), /Height must (ease|follow)/u],
    ["duration 100", (t) => curve(t / 100), /Height must (ease|follow)/u],
    ["duration 150", (t) => curve(t / 150), /Height must (ease|follow)/u],
    ["duration 300", (t) => curve(t / 300), /Height must (ease|follow)/u],
    ["two 100 ms loops", (t) => (t < 200 ? curve((t % 100) / 100) : 1), follows],
    ["overshoot after 200 ms", (t) => (t < 200 ? flat(t) : 1.03), follows],
    ["a one-frame dip", (t) => flat(t) - (t >= 90 && t < 107 ? 0.1 : 0), follows],
    ["leaves the target after finishing", (t) => (t < 260 ? flat(t) : 0.9), /Height must/u],
  ];
  for (const open of [true, false])
    for (const [name, shape, pattern] of cases)
      failing(build({ open, shape }), pattern, `${name} ${open ? "opening" : "closing"}`);
});

test("a failure reports the numbers it measured", () => {
  for (const [input, pattern] of [
    [build({ shape: (t) => curve((t - 100) / 100) }), follows],
    [build({ fadesAt: () => [] }), begins],
    [build({ createdAt: 56 }), beginsAll],
    [build({ fadesAt: (i, t, pair) => (t - 50 < 200 ? pair({ delay: 50 }) : []) }), long],
  ])
    assert.throws(
      () => checkHeightTiming(input),
      ({ message }) =>
        pattern.test(message) &&
        /"clicked":0,"interval":16\.\d+,"limit":50\.\d+,"start":/u.test(message) &&
        /"time":\d+(\.\d+)?,"now":\d+(\.\d+)?,"height":/u.test(message) &&
        /"offending":\[/u.test(message),
    );
});

test("installFadeClock records when each animation was created and keeps the call intact", () => {
  let tick = 0;
  const sandbox = {
    performance: { now: () => (tick += 1) },
    Element: class {
      animate(...args) {
        return { args, self: this, calledAt: sandbox.performance.now() };
      }
    },
  };
  vm.createContext(sandbox);
  // Injected as source text, so it may not reach into this module.
  const created = vm.runInContext(`(${installFadeClock})()`, sandbox);
  const element = new sandbox.Element();
  const result = element.animate({ opacity: [0, 1] }, 200);
  assert.equal(result.self, element);
  assert.deepEqual(JSON.parse(JSON.stringify(result.args)), [{ opacity: [0, 1] }, 200]);
  assert.equal(created.get(result), 1);
  assert.equal(result.calledAt, 2);
});

test("readFades reads each animation's property, creation time and raw timing", () => {
  const animation = (effect, over = {}) => ({
    effect: {
      getKeyframes: () => [
        {
          offset: 0,
          easing: "linear",
          composite: "auto",
          computedOffset: 0,
          opacity: "0",
          filter: "blur(4px)",
        },
        {
          offset: 1,
          easing: "linear",
          composite: "auto",
          computedOffset: 1,
          opacity: "1",
          filter: "none",
        },
      ],
      getTiming: () => effect,
    },
    startTime: 12.5,
    playbackRate: 1,
    ...over,
  });
  const full = animation({ delay: 0, endDelay: 0, iterations: 1, duration: 200 });
  const bare = animation({}, { startTime: null, playbackRate: undefined });
  const created = new WeakMap([[full, 11.5]]);
  const panel = { getAnimations: () => [full, bare] };
  const read = (source) =>
    JSON.parse(JSON.stringify(vm.runInNewContext(`(${readFades})({ panel }, created)`, source)));
  assert.deepEqual(read({ panel, created }), [
    {
      property: "opacity,filter",
      createdAt: 11.5,
      start: 12.5,
      duration: 200,
      delay: 0,
      endDelay: 0,
      iterations: 1,
      playbackRate: 1,
    },
    {
      property: "opacity,filter",
      createdAt: null,
      start: null,
      duration: null,
      delay: null,
      endDelay: null,
      iterations: null,
      playbackRate: null,
    },
  ]);
});
