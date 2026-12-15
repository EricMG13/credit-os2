import assert from "node:assert/strict";
import { test } from "node:test";
import * as proof from "./motion-proof-s4.mjs";

const envelopeMessage = /Height must finish in the 200 ms envelope within three sampled frames/u;

test("buildFixture emits Node Buffers for Playwright route.fulfill", async () => {
  const fixture = await proof.buildFixture();
  assert.equal(Buffer.isBuffer(fixture.script), true);
  assert.equal(Buffer.isBuffer(fixture.modules), true);
  assert.equal(Buffer.isBuffer(fixture.stylesheet), true);
  assert.ok(fixture.script.byteLength > 0);
  assert.ok(fixture.modules.byteLength > 0);
});

test("textFragmentHref keeps hashless URLs anchored at # and appends suffix context with ,-", () => {
  assert.equal(
    proof.leadTextFragmentHref(
      "",
      "The maturity remains due in September.",
      "Evidence against this point",
    ),
    "#:~:text=The%20maturity%20remains%20due%20in%20September.,-Evidence%20against%20this%20point",
  );
  assert.equal(
    proof.leadTextFragmentHref("#modules/CP-3", "Recovery basis unavailable"),
    "#modules/CP-3:~:text=Recovery%20basis%20unavailable",
  );
  assert.equal(
    proof.leadTextFragmentHref("", "The reserve release would defer the payment."),
    "#:~:text=The%20reserve%20release%20would%20defer%20the%20payment.",
  );
});

function steppedFrames(times, heights) {
  return times.map((time, index) => ({ time, height: heights[index] }));
}

test("checkToggleTiming ignores the 0.5 px settle tail on opening and closing", () => {
  const opening = steppedFrames([0, 50, 100, 150, 200, 400], [0, 35, 72, 94, 99.6, 100]);
  assert.deepEqual(proof.checkToggleTiming(opening, 0, 100), { finishMs: 200, frameMs: 50 });

  const closing = steppedFrames([0, 50, 100, 150, 200, 400], [100, 65, 28, 6, 0.4, 0]);
  assert.deepEqual(proof.checkToggleTiming(closing, 100, 0), { finishMs: 200, frameMs: 50 });
});

test("checkToggleTiming allows up to 3 sampled frames in 0.1 ms ticks and handles IEEE-754 drift", () => {
  // 16.6 ms frame interval -> 3 * 16.6 = 49.8 ms; Math.abs(150.2 - 200) is 49.80000000000001 in float.
  const driftBoundary = steppedFrames(
    [0, 16.6, 33.2, 49.8, 66.4, 83, 99.6, 116.2, 132.8, 150.2],
    [0, 10, 22, 36, 51, 66, 80, 91, 98, 100],
  );
  assert.deepEqual(proof.checkToggleTiming(driftBoundary, 0, 100), {
    finishMs: 150.2,
    frameMs: 16.6,
  });

  // 245 ms finish is 45 ms from 200 ms (~2.71 frames at 16.6 ms): within 3 frames, outside 2.
  const thirdFrame = steppedFrames(
    [0, 16.6, 33.2, 49.8, 66.4, 83, 99.6, 228.4, 245],
    [0, 12, 24, 36, 48, 60, 72, 95, 100],
  );
  assert.deepEqual(proof.checkToggleTiming(thirdFrame, 0, 100), {
    finishMs: 245,
    frameMs: 16.6,
  });
});

test("checkToggleTiming rejects fast, slow, un-eased and unfinished controls", () => {
  const fast = steppedFrames(
    [0, 16.6, 33.2, 49.8, 66.4, 83, 99.6, 116.2],
    [0, 18, 36, 54, 72, 88, 97, 100],
  );
  assert.throws(() => proof.checkToggleTiming(fast, 0, 100), envelopeMessage);

  const slow = steppedFrames(
    [0, 16.6, 33.2, 49.8, 66.4, 83, 99.6, 233.4, 250],
    [0, 12, 24, 36, 48, 60, 72, 95, 100],
  );
  assert.throws(() => proof.checkToggleTiming(slow, 0, 100), envelopeMessage);

  const notSettledWithinHalfPx = steppedFrames(
    [0, 50, 100, 150, 200, 400],
    [0, 35, 72, 94, 99.4, 100],
  );
  assert.throws(() => proof.checkToggleTiming(notSettledWithinHalfPx, 0, 100), envelopeMessage);

  const singleIntermediate = steppedFrames([0, 100, 200], [0, 50, 100]);
  assert.throws(
    () => proof.checkToggleTiming(singleIntermediate, 0, 100),
    /Height must ease through intermediate values/u,
  );

  const unfinished = steppedFrames([0, 50, 100, 150, 200], [0, 25, 50, 75, 95]);
  assert.throws(() => proof.checkToggleTiming(unfinished, 0, 100), envelopeMessage);
});
