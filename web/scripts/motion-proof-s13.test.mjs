import assert from "node:assert/strict";
import { test } from "node:test";
import vm from "node:vm";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import * as proof from "./motion-proof-s13.mjs";

const { settleLimit, clippedRight, waitForPaletteMediaAtRest, arm, measured } = proof;

function framesFrom(times) {
  return times.map((time) => ({ time }));
}

test("settleLimit uses the active-window max frame gap for a SwiftShader stall trace", () => {
  // Exact measured SwiftShader active-stall trace: #0..#5 active, then 26 idle 16.7 ms frames.
  const active = [0.0, 16.6, 33.3, 149.9, 166.6, 300.0];
  const idle = Array.from({ length: 26 }, (_, index) => 300.0 + (index + 1) * 16.7);
  const frames = framesFrom([...active, ...idle]);
  const committed = 0;
  const settled = 5;
  const settleMs = frames[settled].time - frames[committed].time;

  assert.equal(settleLimit(frames, committed, settled), 466.8);
  assert.ok(settleMs <= settleLimit(frames, committed, settled));
});

test("settleLimit rejects slow settles at 60 Hz and steady 100 ms SwiftShader cadence", () => {
  // 60 Hz (~16.7 ms) frames settling at 300 ms (> 233.4 ms limit).
  const sixtyHz = framesFrom([
    ...Array.from({ length: 18 }, (_, index) => index * 16.7),
    300,
    ...Array.from({ length: 13 }, (_, index) => 300 + (index + 1) * 16.7),
  ]);
  const sixtyHzSettleMs = sixtyHz[18].time - sixtyHz[0].time;
  assert.equal(settleLimit(sixtyHz, 0, 18), 233.4);
  assert.ok(sixtyHzSettleMs > settleLimit(sixtyHz, 0, 18));

  // Steady ~100 ms frames settling at 500 ms (> 400 ms limit).
  const swiftShader = framesFrom(Array.from({ length: 32 }, (_, index) => index * 100));
  const swiftShaderSettleMs = swiftShader[5].time - swiftShader[0].time;
  assert.equal(settleLimit(swiftShader, 0, 5), 400);
  assert.ok(swiftShaderSettleMs > settleLimit(swiftShader, 0, 5));
});

test("settleLimit falls back to overall median when end <= start", () => {
  const frames = framesFrom([
    0.0,
    16.6,
    33.3,
    149.9,
    166.6,
    300.0,
    ...Array.from({ length: 26 }, (_, index) => 300.0 + (index + 1) * 16.7),
  ]);
  assert.equal(settleLimit(frames, 0, 0), 233.4);
});

test("clippedRight parses scientific-notation percentages", () => {
  assert.equal(clippedRight("inset(0px 7.50636e-05% 0px 0px)"), 7.50636e-5);
  assert.equal(clippedRight("inset(0px 50% 0px 0px)"), 50);
  assert.equal(clippedRight("inset(0px 0px 0px 0px)"), 0);
  assert.equal(clippedRight("none"), 0);
});

test(
  "waitForPaletteMediaAtRest awaits multi-frame settlement and rejects when stuck off-target",
  { timeout: 60_000 },
  async () => {
    const browser = await browserLauncher.launchBrowser();
    try {
      const page = await browser.newPage();
      await page.setContent(`
        <div class="cs-dialog">
          <div role="option" aria-selected="true">
            <div data-motion style="width: 120px; height: 24px; transform: translate3d(0px, -40px, 0px)">
              Option
            </div>
          </div>
        </div>
      `);
      await page.evaluate(() => {
        const motion = document.querySelector("[data-motion]");
        window.__frames = 0;
        const step = () => {
          window.__frames += 1;
          if (window.__frames < 5) {
            motion.style.transform = "translate3d(0px, -40px, 0px)";
            requestAnimationFrame(step);
          } else {
            motion.style.transform = "none";
          }
        };
        requestAnimationFrame(step);
      });

      await waitForPaletteMediaAtRest(page);
      const settled = await page.evaluate(() => ({
        frames: window.__frames,
        transform: getComputedStyle(document.querySelector("[data-motion]")).transform,
      }));
      assert.ok(settled.frames >= 5, `expected >= 5 frames, got ${settled.frames}`);
      assert.equal(settled.transform, "none");

      await page.setContent(`
        <div class="cs-dialog">
          <div role="option" aria-selected="true">
            <div data-motion style="width: 120px; height: 24px; transform: translate3d(0px, -20px, 0px)">
              Option
            </div>
          </div>
        </div>
      `);
      await assert.rejects(() => waitForPaletteMediaAtRest(page, 120), /did not settle/u);
    } finally {
      await browser.close();
    }
  },
);

function makeS13Sandbox() {
  const rafQueue = [];
  const animations = [];
  class FakeAnimation {
    constructor(endTime) {
      this._startTime = null;
      this.playState = "running";
      this.pending = true;
      this.currentTime = 0;
      this.effect = endTime === null ? null : { getComputedTiming: () => ({ endTime }) };
    }
    pause() {
      this.playState = "paused";
      this.pending = false;
    }
    play() {
      this.playState = "running";
      this.pending = false;
    }
    finish() {
      this.playState = "finished";
      this.pending = false;
      this.currentTime = this.effect.getComputedTiming().endTime;
    }
  }
  Object.defineProperty(FakeAnimation.prototype, "startTime", {
    configurable: true,
    get() {
      return this._startTime;
    },
    set(value) {
      this._startTime = value;
      this.playState = "running";
      this.pending = false;
    },
  });
  const rect = () => ({ top: 0, left: 0, width: 10, height: 10 });
  const host = { id: "opt-0", getBoundingClientRect: rect };
  const marker = {
    parentElement: host,
    matches: (sel) => sel === "[data-motion]",
    getAttribute: (name) => (name === "aria-hidden" ? "true" : null),
    getBoundingClientRect: rect,
  };
  const root = {
    querySelectorAll: () => [marker],
    querySelector: () => ({ getAttribute: () => "opt-0" }),
  };
  const originalAnimate = function () {
    const anim = new FakeAnimation(200);
    animations.push(anim);
    return anim;
  };
  const sandbox = {
    Animation: FakeAnimation,
    Element: { prototype: { animate: originalAnimate } },
    DOMMatrixReadOnly: class {
      isIdentity = true;
    },
    performance: Object.create({ now: () => 1000 }),
    document: {
      querySelector: () => root,
      getAnimations: () => animations,
    },
    getComputedStyle: () => ({ opacity: "1", transform: "none", clipPath: "none" }),
    requestAnimationFrame: (callback) => {
      rafQueue.push(callback);
      return rafQueue.length;
    },
    setTimeout,
    queueMicrotask,
    __motionProbe: {
      sample: async () => ({ settled: true, overflow: false, atRest: [], frames: 1 }),
    },
  };
  sandbox.window = sandbox;
  const context = vm.createContext(sandbox);
  const page = {
    isClosed: () => false,
    evaluate: (fn, arg) => {
      if (arg === undefined) return vm.runInContext(`(${fn.toString()})()`, context);
      sandbox.__arg = arg;
      return vm.runInContext(`(${fn.toString()})(window.__arg)`, context);
    },
  };
  return { sandbox, page, rafQueue, animations, FakeAnimation, originalAnimate };
}

test("arm holds WAAPI animations across startTime and skips invalid effects", async () => {
  const { sandbox, page, rafQueue, animations, FakeAnimation, originalAnimate } = makeS13Sandbox();
  animations.push(new FakeAnimation(null), new FakeAnimation(Infinity));

  await arm(page, ".cs-dialog", "palette");
  const heldAnim = sandbox.Element.prototype.animate.call({});
  heldAnim.startTime = 1000;
  heldAnim.play();
  await Promise.resolve();

  assert.equal(heldAnim.playState, "paused");
  assert.equal(heldAnim.currentTime, 0);

  rafQueue.shift()();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(heldAnim.playState, "paused");
  assert.ok(Math.abs(heldAnim.currentTime - 1000 / 60) < 1e-6);

  sandbox.__s13Abort();
  delete sandbox.performance.now;
  assert.equal(heldAnim.playState, "running");
  assert.equal(sandbox.Element.prototype.animate, originalAnimate);
});

test("measured restores performance.now and animate prototype when action throws", async () => {
  const { sandbox, page, originalAnimate } = makeS13Sandbox();

  await assert.rejects(
    () =>
      measured(page, ".cs-dialog", "palette", false, async () => {
        sandbox.Element.prototype.animate.call({});
        throw new Error("action failed");
      }),
    /action failed/u,
  );
  assert.equal(Object.hasOwn(sandbox.performance, "now"), false);
  assert.equal(sandbox.performance.now(), 1000);
  assert.equal(sandbox.Element.prototype.animate, originalAnimate);
});
