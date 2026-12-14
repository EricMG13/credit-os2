import assert from "node:assert/strict";
import { test } from "node:test";
import browserLauncher from "../../docs/design/preview/test-browser.cjs";
import * as proof from "./motion-proof-s13.mjs";

const { settleLimit, clippedRight, waitForPaletteMediaAtRest } = proof;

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
