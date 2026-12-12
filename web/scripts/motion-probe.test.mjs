import assert from "node:assert/strict";
import { test } from "node:test";
import { animationCounts, motionState } from "./motion-probe.mjs";

function animation(duration, activeDuration = duration) {
  return { effect: { getComputedTiming: () => ({ duration, activeDuration }) } };
}

test("an instant exit with a redundant style write stays still", () => {
  const counts = animationCounts([animation(0)]);
  assert.equal(motionState({ changed: {}, styleMutations: 1, ...counts }), "still");
  assert.deepEqual(counts, { animationCount: 0, instantAnimations: 1 });
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "still");
});

test("positive duration or active duration counts as motion", () => {
  const counts = animationCounts([animation(150), animation(0, 80), animation(0)]);
  assert.deepEqual(counts, { animationCount: 2, instantAnimations: 1 });
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "moved");
});

test("a sampled change counts as motion without an animation", () => {
  const counts = animationCounts([]);
  assert.equal(
    motionState({ changed: { card: ["opacity"] }, styleMutations: 1, ...counts }),
    "moved",
  );
  assert.equal(motionState({ changed: {}, styleMutations: 0, ...counts }), "still");
});
