import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";
import * as proof from "./motion-proof-s3a.mjs";

const { checkHeightTiming, installMotionClock } = proof;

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
const flat = (t) => curve(t / 200);

const EASING = "cubic-bezier(0.2, 0, 0, 1)";
const fade = (property, start, over = {}) => ({
  property,
  createdAt: start + 0.5,
  start,
  duration: 200,
  delay: 0,
  endDelay: 0,
  iterations: 1,
  playbackRate: 1,
  easing: EASING,
  keyframeEasings: ["linear", "linear"],
  events: [],
  ...over,
});
const finish = (start, over = {}) => ({
  type: "finish",
  at: start + 205,
  currentTime: 200,
  timelineTime: start + 205,
  ...over,
});
const cancel = (start) => ({ type: "cancel", at: start + 225, currentTime: null });
const opacityAt = (start, over = {}) =>
  fade("opacity", start, { events: [finish(start), cancel(start)], ...over });

// Recorded on the correct panel in Chrome at 4x and 8x CPU slowdown (the 8 toggles of
// writes-4x.jsonl and writes-8x.jsonl): [rate, open, before, after, clicked and opacity finish
// timelineTime as ms from the opacity start, "ms from the opacity start:height in px" writes].
// The fades' raw timing is the measured 200/0/0/1/1; their easing is synthesized, not recorded.
const recorded = [
  [
    4,
    true,
    0,
    209.5,
    -24,
    210.7,
    "1.2:0 6.2:1.88115 25.3:53.538 39.3:102.087 54.4:134.521 67.9:155.002 82.5:170.869 96.9:181.907 111.9:190.84 129.4:198.246 146.6:203.663 164.2:206.967 178.9:208.68 195.3:209.456 212.8:auto",
  ],
  [
    4,
    false,
    209.5,
    0,
    -19.8,
    214.7,
    "1.1:auto 4.5:208.235 20:176.766 35.8:115.972 49.6:82.2873 64.7:58.3346 79.4:42.3902 94.6:28.9915 111.1:19.1779 125.2:12.7746 139.4:7.68478 155.6:3.8921 170.5:1.60575 185.2:0.41081 202.7:0",
  ],
  [
    4,
    true,
    0,
    134,
    -10,
    202.6,
    "1.7:0 4.4:0.502099 16.8:14.0186 23.5:31.5447 37.9:63.5345 54.6:87.1351 71.9:102.171 87.3:111.51 104.8:119.603 121.5:125.045 138.5:128.899 155.3:131.387 171.6:133.046 188.2:133.833 204.8:auto",
  ],
  [
    4,
    false,
    134,
    0,
    -7.3,
    215.4,
    "0.7:auto 2.1:133.882 19.3:115.514 37.5:70.4655 51.2:51.4156 68.2:34.8577 83.6:24.1377 100.6:15.9602 117.4:10.3711 134.6:5.88503 151.3:3.14393 168:1.26311 184.6:0.262761 201.7:0",
  ],
  [
    8,
    true,
    0,
    209.5,
    -40.6,
    216,
    "2:0 9.7:5.97759 44.8:116.838 81.2:169.027 111.1:190.322 136.6:200.926 161:206.496 185.6:209.143 210.2:auto",
  ],
  [
    8,
    false,
    209.5,
    0,
    -45.9,
    227.9,
    "2.9:auto 13.2:198.276 49.2:84.2438 78.6:42.3902 106.7:21.355 135.9:8.88392 169.5:1.7241 196.7:0.0158501 224.4:0",
  ],
  [
    8,
    true,
    0,
    134,
    -19.3,
    200.1,
    "3.5:0 7.3:1.69204 22.5:28.8358 35.8:59.8224 48.1:78.8286 61:93.1413 73.7:103.59 87.3:111.51 102.3:118.442 120:124.496 135.7:128.318 152.9:131.129 170.7:132.973 186.8:133.804 204:auto",
  ],
  [
    8,
    false,
    134,
    0,
    -16.4,
    206.8,
    "1.5:auto 7.4:132.308 24.3:102.455 38.4:70.4655 51.2:51.4156 63.7:38.1678 76.1:29.0504 93.7:19.0039 109.7:12.6046 127.1:7.67444 144.9:4.05105 162.8:1.71763 175.8:0.692047 194.2:0.0409121 211.1:0",
  ],
];
// A panel opening (0 to size px) or closing. Writes follow `shape(ms since the fade start)` on a frame
// grid (first write `lag` ms in); the target is written at `terminalAt` and once more a frame later.
// `edit` rewrites the [{t, p}] progress list and `rewrite` the final writes; `painted` gives the
// painted heights as fractions of the way from start to end (default: the writes).
function build({
  open = true,
  size = 100,
  clicked = 0,
  base = 50,
  lag = 3,
  step = 16.7,
  shape = flat,
  terminalAt = 205,
  terminal = true,
  times,
  edit = (list) => list,
  rewrite = (writes) => writes,
  opacity = {},
  filter = {},
  extra = [],
  painted,
  foreign = [],
  styles,
} = {}) {
  const before = open ? 0 : size;
  const after = open ? size : 0;
  const grid = [];
  for (let t = lag; t < Math.min(terminalAt, 200); t += step) grid.push(t);
  const list = edit((times ?? grid).map((t) => ({ t, p: shape(t) })));
  const at = (p) => before + (after - before) * p;
  const target = open ? "auto" : "0px";
  const writes = rewrite([
    { at: base + 1, value: open ? "0px" : "auto" },
    ...list.map(({ t, p }) => ({ at: base + t, value: `${at(p)}px` })),
    ...(terminal
      ? [
          { at: base + terminalAt, value: target },
          { at: base + terminalAt + 16.7, value: target },
        ]
      : []),
  ]);
  const fractions = painted ?? [0, ...list.map(({ p }) => Math.min(1, Math.max(0, p))), 1, 1];
  const named = styles?.map((value) =>
    value === "INITIAL" ? (open ? "0px" : "auto") : value === "TARGET" ? target : value,
  );
  const shown =
    named ?? fractions.map((p, i) => (i >= fractions.length - 2 ? target : `${at(p)}px`));
  return {
    clicked,
    open,
    before,
    after,
    foreign,
    styles: shown,
    animations: [
      opacity === null ? null : opacityAt(base, opacity),
      filter === null ? null : fade("filter", base, filter),
      ...extra,
    ].filter(Boolean),
    writes,
    heights: fractions.map(at),
  };
}

function fromRecorded([, open, before, after, clicked, timeline, tokens], reshape) {
  const start = 100;
  const points = tokens.split(" ").map((token) => token.split(":"));
  const writes = points.map(([ms, value], i) => {
    const at = start + Number(ms);
    if (value === "auto") return { at, value };
    if (i === 0 || i === points.length - 1) return { at, value: `${value}px` };
    return { at, value: `${reshape(Number(value), Number(ms), before, after)}px` };
  });
  const shown = writes
    .filter(({ value }) => value.endsWith("px"))
    .map(({ value }) => parseFloat(value));
  return {
    clicked: start + clicked,
    open,
    before,
    after,
    foreign: [],
    styles: [
      open ? "0px" : "auto",
      ...shown.map((px) => `${px}px`),
      ...Array(2).fill(open ? "auto" : "0px"),
    ],
    animations: [
      opacityAt(start, {
        events: [finish(start, { timelineTime: start + timeline }), cancel(start)],
      }),
      fade("filter", start),
    ],
    writes,
    heights: [before, ...shown, after, after],
  };
}
const late30 = (px, ms, before, after) => before + (after - before) * curve((ms - 30) / 140);

const bad = (input, pattern) => assert.throws(() => checkHeightTiming(input), pattern);
const label = (row) => `${row[0]}x ${row[1] ? "opening" : "closing"}`;
for (const row of recorded) {
  test(`recorded ${label(row)} trace passes`, () => {
    checkHeightTiming(fromRecorded(row, (px) => px));
  });
  test(`recorded ${label(row)} trace fails when the height is 30 ms late and 140 ms long`, () => {
    bad(fromRecorded(row, late30), /Height must/u);
  });
}

const eases = /Height must ease through intermediate values/u;
const fellBack = /Painted height must not fall back/u;
const bounded = /Painted height must stay between its start and end/u;
const settles = /Painted height must settle at its end/u;
const foreignFound = /The panel must have no CSS transition or animation/u;
const stranded = /Painted height must be at its end once the target is written/u;
const slow = /opacity fade must finish within 250 ms/u;
const repeats = /must not repeat a property/u;
const oneFade = /exactly one opacity fade/u;
const timed = /must have a start and a creation time/u;
const afterClick = /must be created after the click/u;
const together = /must start with the opacity fade/u;
const nearCreation = /must start within 40 ms of its creation/u;
const clickStart = /opacity fade must start within 200 ms of the click/u;
const easing = /opacity fade must use the panel's easing/u;
const linearKeys = /opacity fade's keyframes must be linear/u;
const once = /opacity fade must finish exactly once/u;
const at200 = /opacity fade must finish at 200 ms of its own time/u;
const whole = /opacity fade must run its full 200 ms/u;
const kept = /opacity fade must not be cancelled before it finishes/u;
const reaches = /Height must end at its target value/u;
const holds = /Height must stay at its target once it is written/u;
const inPx = /Height must be written in px until it ends/u;
const within = /Height must stay between its start and its target/u;
const down = /Height must not fall back while it eases/u;
const closes = /Height must reach its target 195 to 250 ms after the fade starts/u;
const enough = /Height must be written at least 3 times while it eases/u;
const follows = /Height must follow the panel's easing/u;
// A height that ends before 195 ms is also caught by the time its target is written.
const timing = /Height must (follow the panel's easing|reach its target)/u;

const passes = {
  "a 100 px panel": {},
  "a 40 px panel": { size: 40 },
  "a 40 px panel with callbacks 35 ms late": { size: 40, lag: 35 },
  "a height 4 ms late": { shape: (t) => curve((t - 4) / 200) },
  "the target 195 ms in": { terminalAt: 195 },
  "the target 250 ms in": { terminalAt: 250 },
  "three writes while easing": { times: [20, 90, 150] },
  "a filter created 40 ms after its start": { filter: { createdAt: 90 } },
  "a filter starting 5 ms after the opacity fade": { filter: { start: 55, createdAt: 55 } },
  "an opacity fade starting 200 ms after the click": {
    base: 200,
    filter: { start: 200, createdAt: 200.5 },
  },
  "a finish 199.5 ms in": {
    opacity: { events: [finish(50, { timelineTime: 249.5 }), cancel(50)] },
  },
  "a finish 250 ms in": {
    opacity: { events: [finish(50, { timelineTime: 300 }), cancel(50)] },
  },
};
for (const [name, input] of Object.entries(passes))
  for (const open of [true, false])
    test(`passes: ${name}, ${open ? "opening" : "closing"}`, () => {
      checkHeightTiming(build({ ...input, open }));
    });

const cancelAt = (type) => ({ type, at: 190, currentTime: null });
const fall = (list) => [
  ...list.slice(0, 5),
  { t: list[4].t + 1, p: list[4].p - 0.01 },
  ...list.slice(5),
];
// Each case fails through one guard only; removing that guard makes it pass (see the report).
const guards = [
  ["a jump", eases, { shape: (t) => (t > 0 ? 1 : 0), painted: [0, 1, 1, 1] }],
  ["one painted intermediate", eases, { painted: [0, 0.4, 1, 1] }],
  ["painted height falls back", fellBack, { painted: [0, 0.3, 0.6, 0.45, 0.8, 1, 1] }],
  ["painted height starts beyond its start", bounded, { painted: [-0.03, 0.2, 0.5, 0.8, 1, 1] }],
  ["painted height ends mid-way", settles, { painted: [0, 0.3, 0.6, 0.8] }],
  [
    "a CSS transition listed, painted heights normal",
    foreignFound,
    { foreign: [{ type: "CSSTransition", property: "height" }] },
  ],
  [
    "a CSS animation listed, painted heights normal",
    foreignFound,
    { foreign: [{ type: "CSSAnimation", property: null }] },
  ],
  [
    "painted height lagging after the target is written",
    stranded,
    {
      painted: [0, 0.2, 0.4, 0.6, 0.8, 0.9, 1],
      styles: ["INITIAL", "10px", "TARGET", "TARGET", "TARGET", "TARGET", "TARGET"],
    },
  ],
  [
    "a finish 250.1 ms in",
    slow,
    { opacity: { events: [finish(50, { timelineTime: 300.1 }), cancel(50)] } },
  ],
  ["a second filter", repeats, { extra: [fade("filter", 50)] }],
  ["a second opacity fade", oneFade, { extra: [fade("opacity", 50)], filter: null }],
  ["only a filter", oneFade, { opacity: null }],
  ["a filter without a start", timed, { base: 2, filter: { start: null } }],
  ["a filter without a creation time", timed, { base: 2, filter: { createdAt: null } }],
  ["a filter with a NaN creation time", timed, { filter: { createdAt: Number.NaN } }],
  [
    "a filter created before the click",
    afterClick,
    { clicked: 30, base: 30, filter: { createdAt: 25 } },
  ],
  [
    "a filter 5.1 ms after the opacity fade",
    together,
    { filter: { start: 55.1, createdAt: 55.1 } },
  ],
  [
    "a filter 5.1 ms before the opacity fade",
    together,
    { filter: { start: 44.9, createdAt: 44.9 } },
  ],
  ["a later restart of the filter", together, { filter: { start: 150, createdAt: 150.5 } }],
  ["a filter created 40.5 ms after its start", nearCreation, { filter: { createdAt: 90.5 } }],
  ["a filter created 40.5 ms before its start", nearCreation, { filter: { createdAt: 9.5 } }],
  [
    "an opacity fade 201 ms after the click",
    clickStart,
    { base: 201, filter: { start: 201, createdAt: 201.5 } },
  ],
  ["linear opacity easing", easing, { opacity: { easing: "linear" } }],
  ["ease-in-out opacity easing", easing, { opacity: { easing: "ease-in-out" } }],
  ["stepped opacity easing", easing, { opacity: { easing: "steps(2, end)" } }],
  ["no opacity easing", easing, { opacity: { easing: null } }],
  ["an eased keyframe", linearKeys, { opacity: { keyframeEasings: ["linear", "ease-in"] } }],
  ["opacity cancelled at 140 ms", once, { opacity: { events: [cancelAt("cancel")] } }],
  ["two finish events", once, { opacity: { events: [finish(50), finish(50), cancel(50)] } }],
  [
    "a finish forced at 140 ms",
    whole,
    { opacity: { events: [finish(50, { timelineTime: 190 }), cancel(50)] } },
  ],
  [
    "a finish at current time 150",
    at200,
    { opacity: { events: [finish(50, { currentTime: 150 }), cancel(50)] } },
  ],
  ["a cancel before the finish", kept, { opacity: { events: [cancelAt("cancel"), finish(50)] } }],
  [
    "Motion no longer writing the height",
    reaches,
    { times: [], terminal: false, painted: [0, 0.2, 0.5, 0.8, 1, 1] },
  ],
  [
    "a height that never reaches its target",
    reaches,
    { shape: (t) => 0.9 * flat(t), terminal: false },
  ],
  [
    "a write after the target",
    holds,
    { rewrite: (writes) => [...writes, { at: 300, value: "30px" }] },
  ],
  [
    "a value that is not px before the target",
    inPx,
    { rewrite: (writes) => writes.toSpliced(5, 0, { at: 90, value: "calc(1px)" }) },
  ],
  [
    "a write beyond the target",
    within,
    { shape: (t) => (t < 160 ? flat(t) : 1.03), painted: [0, 0.3, 0.6, 1, 1] },
  ],
  [
    "a write beyond the start",
    within,
    { edit: (list) => [{ t: 5, p: -0.03 }, ...list], painted: [0, 0.3, 0.6, 1, 1] },
  ],
  ["a 1% fall between writes", down, { edit: fall, painted: [0, 0.3, 0.6, 1, 1] }],
  ["the target 194.9 ms in", closes, { terminalAt: 194.9 }],
  ["the target 250.1 ms in", closes, { terminalAt: 250.1 }],
  ["two writes while easing", enough, { times: [20, 90] }],
  ["a height 6 ms late", follows, { shape: (t) => curve((t - 6) / 200) }],
  ["a height 10 ms late", follows, { shape: (t) => curve((t - 10) / 200) }],
  ["a height 190 ms long", timing, { shape: (t) => curve(t / 190) }],
  ["a height 210 ms long", follows, { shape: (t) => curve(t / 210) }],
  ["a linear height", follows, { shape: (t) => Math.min(1, t / 200) }],
  ["a height 30 ms late and 140 ms long", timing, { shape: (t) => curve((t - 30) / 140) }],
];
const changed = { duration: 199, delay: 1, endDelay: 1, iterations: 2, playbackRate: 0.5 };
for (const [key, value] of Object.entries(changed))
  for (const property of ["opacity", "filter"])
    guards.push([
      `${property} ${key} ${value}`,
      new RegExp(`must have ${key} `, "u"),
      { [property]: { [key]: value } },
    ]);
// The late height is also tried on a 40 px panel with callbacks 35 ms late.
guards.push([
  "a 40 px panel 30 ms late and 140 ms long, callbacks 35 ms late",
  timing,
  { size: 40, lag: 35, shape: (t) => curve((t - 30) / 140) },
]);
for (const [name, pattern, input] of guards)
  for (const open of [true, false])
    test(`fails: ${name}, ${open ? "opening" : "closing"}`, () => {
      bad(build({ ...input, open }), pattern);
    });

test("a failure reports the numbers it measured", () => {
  assert.throws(
    () => checkHeightTiming(build({ shape: (t) => curve((t - 10) / 200) })),
    ({ message }) =>
      follows.test(message) &&
      /"clicked":0,"opacity":\{"property":"opacity","createdAt":50\.5,"start":50,/u.test(message) &&
      /"events":\[\{"type":"finish"/u.test(message) &&
      /"writes":\[\{"at":\d+(\.\d+)?,"p":0\.\d+,"deviation":-?\d/u.test(message) &&
      /"terminal":205,"heights":\[0,/u.test(message) &&
      /"offending":\[\{"at":/u.test(message),
  );
});

// The recorder runs in the page, so it is tried in a sandbox that has the few browser parts it uses.
function pageWith() {
  let tick = 0;
  const frames = [];
  const observers = [];
  const sandbox = {
    performance: { now: () => (tick += 1) },
    queueMicrotask,
    requestAnimationFrame: (callback) => frames.push(callback),
    MutationObserver: class {
      constructor(callback) {
        this.callback = callback;
        this.pending = 0;
        observers.push(this);
      }
      observe(node, options) {
        this.options = { node, ...options };
      }
      takeRecords() {
        return this.pending ? [this.pending--] : [];
      }
      disconnect() {
        this.stopped = true;
      }
    },
    Element: class {
      constructor() {
        this.style = { height: "0px" };
      }
      animate(...args) {
        return sandbox.make(args, this);
      }
    },
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  const clock = vm.runInContext(`(${installMotionClock})()`, sandbox);
  // A style write, delivered to the observer as a microtask like the browser does.
  const write = (panel, value) => {
    panel.style.height = value;
    observers.at(-1).pending += 1;
    queueMicrotask(() => observers.at(-1).callback([{}]));
  };
  return { sandbox, clock, frames, write, now: () => tick };
}
const keyframes = [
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
    easing: "ease-in",
    composite: "auto",
    computedOffset: 1,
    opacity: "1",
    filter: "none",
  },
];
const plain = (value) => JSON.parse(JSON.stringify(value));
const settle = () => new Promise((resolve) => setImmediate(resolve));

test("the recorder stamps a write made in an animation-frame callback with its entry time", async () => {
  const { sandbox, clock, frames, write, now } = pageWith();
  const panel = new sandbox.Element();
  const stop = clock.begin(panel);
  const seen = [];
  const id = sandbox.window.requestAnimationFrame(function (time) {
    seen.push([this, time]);
    write(panel, "10px");
  });
  assert.equal(id, 1, "the native request id is returned");
  const thisArg = {};
  const entry = now() + 1;
  frames[0].call(thisArg, 1234);
  assert.deepEqual(seen, [[thisArg, 1234]]);
  await settle();
  write(panel, "20px");
  write(panel, "20px");
  await settle();
  write(panel, "30px");
  const { writes } = stop();
  assert.deepEqual(plain(writes.map(({ value }) => value)), ["10px", "20px", "30px"]);
  assert.equal(writes[0].at, entry, "inside the callback: the time it began");
  assert.ok(writes[1].at > entry && writes[2].at > writes[1].at, "outside: the time of the write");
});

test("the recorder keeps the animation-frame callback's result and a throw", async () => {
  const { sandbox, frames, write, clock } = pageWith();
  const panel = new sandbox.Element();
  const stop = clock.begin(panel);
  sandbox.window.requestAnimationFrame(() => {
    throw new Error("callback failed");
  });
  assert.throws(() => frames[0](1), /callback failed/u);
  await settle();
  write(panel, "5px");
  assert.ok(stop().writes[0].at > 1, "the throw did not leave the stamp set");
});

test("the recorder passes animate through and records each animation from its creation", async () => {
  const { sandbox, clock } = pageWith();
  const panel = new sandbox.Element();
  const listeners = {};
  let startTime = null;
  let release;
  const animation = {
    effect: {
      getKeyframes: () => keyframes,
      getTiming: () => ({
        duration: 200,
        delay: 0,
        endDelay: 0,
        iterations: 1,
        easing: "cubic-bezier(0.2, 0, 0, 1)",
      }),
    },
    get startTime() {
      return startTime;
    },
    playbackRate: 1,
    ready: new Promise((resolve) => {
      release = resolve;
    }),
    addEventListener: (type, listener) => (listeners[type] = listener),
  };
  const calls = [];
  sandbox.make = (args, element) => {
    calls.push({ args, element, at: sandbox.performance.now() });
    return animation;
  };
  panel.animate({ opacity: [0, 1] }, { duration: 200 });
  const before = clock.begin(panel);
  assert.deepEqual(plain(before().animations), []);
  const stop = clock.begin(panel);
  const result = panel.animate({ opacity: [0, 1] }, { duration: 200 });
  assert.equal(result, animation);
  assert.equal(calls[1].element, panel);
  assert.deepEqual(JSON.parse(JSON.stringify(calls[1].args)), [
    { opacity: [0, 1] },
    { duration: 200 },
  ]);
  startTime = 77;
  release();
  await settle();
  startTime = null; // Motion's cancel clears it after the finish
  listeners.finish({ currentTime: 200, timelineTime: 300 });
  listeners.cancel({ currentTime: null, timelineTime: undefined });
  const { animations } = stop();
  assert.equal(animations.length, 1, "only the animations since begin");
  const [record] = animations;
  assert.equal(record.createdAt, calls[1].at - 1, "taken just before the call");
  assert.deepEqual(
    plain({ ...record, events: record.events.map((event) => ({ ...event, at: undefined })) }),
    {
      property: "opacity,filter",
      createdAt: record.createdAt,
      start: 77,
      duration: 200,
      delay: 0,
      endDelay: 0,
      iterations: 1,
      playbackRate: 1,
      easing: "cubic-bezier(0.2, 0, 0, 1)",
      keyframeEasings: ["linear", "ease-in"],
      events: [
        { type: "finish", currentTime: 200, timelineTime: 300 },
        { type: "cancel", currentTime: null, timelineTime: null },
      ],
    },
  );
});

test("the recorder keeps a missing start null when the animation is cancelled before it is ready", async () => {
  const { sandbox, clock } = pageWith();
  const panel = new sandbox.Element();
  sandbox.make = () => ({
    effect: { getKeyframes: () => keyframes, getTiming: () => ({}) },
    startTime: null,
    ready: Promise.reject(new Error("AbortError")),
    addEventListener: () => {},
  });
  const stop = clock.begin(panel);
  panel.animate({ opacity: [0, 1] }, 200);
  await settle();
  const [record] = stop().animations;
  assert.equal(record.start, null);
  assert.equal(record.playbackRate, null);
  assert.equal(record.duration, null);
});

test("the recorder records a height once, observes style attributes only and stops cleanly", async () => {
  const { sandbox, clock, write } = pageWith();
  const panel = new sandbox.Element();
  const stop = clock.begin(panel);
  write(panel, "0px"); // a style change that is not a new height (opacity, filter)
  write(panel, "4px");
  write(panel, "4px");
  await settle();
  const { writes } = stop();
  assert.deepEqual(plain(writes.map(({ value }) => value)), ["4px"]);
});

// A browser-made animation: a CSSTransition or CSSAnimation, which the animate wrapper never sees.
test("the recorder lists animations on an element that its animate wrapper did not make", () => {
  const { sandbox, clock } = pageWith();
  class CSSTransition {
    transitionProperty = "height";
  }
  class CSSAnimation {
    animationName = "grow";
  }
  const panel = new sandbox.Element();
  const made = { effect: { getKeyframes: () => keyframes, getTiming: () => ({}) } };
  made.ready = new Promise(() => {});
  made.addEventListener = () => {};
  sandbox.make = () => made;
  panel.animate({ opacity: [0, 1] }, 200);
  const transition = new CSSTransition();
  const animation = new CSSAnimation();
  panel.getAnimations = () => [made];
  assert.deepEqual(plain(clock.foreign(panel)), [], "the wrapper's own animation is not foreign");
  panel.getAnimations = () => [made, transition, animation];
  assert.deepEqual(plain(clock.foreign(panel)), [
    { type: "CSSTransition", property: "height" },
    { type: "CSSAnimation", property: "grow" },
  ]);
});

// Callers can only change the rate after animate() returns, so it is read again at each latch.
for (const moment of ["ready", "finish", "cancel"])
  test(`the recorder records a playbackRate set after animate returns, read at ${moment}`, async () => {
    const { sandbox, clock } = pageWith();
    const panel = new sandbox.Element();
    const listeners = {};
    let release;
    const animation = {
      effect: { getKeyframes: () => keyframes, getTiming: () => ({ duration: 200 }) },
      startTime: 5,
      playbackRate: 1,
      ready: new Promise((resolve) => {
        release = resolve;
      }),
      addEventListener: (type, listener) => (listeners[type] = listener),
    };
    sandbox.make = () => animation;
    const stop = clock.begin(panel);
    panel.animate({ opacity: [0, 1] }, { duration: 200 });
    animation.playbackRate = 0.5;
    if (moment === "ready") release();
    else listeners[moment]({ currentTime: 200, timelineTime: 300 });
    await settle();
    assert.equal(stop().animations[0].playbackRate, 0.5);
  });
