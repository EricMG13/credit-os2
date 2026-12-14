import assert from "node:assert/strict";
import { test } from "node:test";
import * as proof from "./motion-proof-s13.mjs";

const { settleLimit, clippedRight } = proof;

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
