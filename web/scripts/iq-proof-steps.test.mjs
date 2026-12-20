import assert from "node:assert/strict";
import { test } from "node:test";
import { park, runGuarded } from "./iq-proof-steps.mjs";

const clean = { assertOffline() {} };
const dirty = (message) => ({
  assertOffline() {
    throw new Error(message);
  },
});

test("a guard failure does not replace the journey's own error", async () => {
  const own = new Error("journey broke");
  await assert.rejects(
    () => runGuarded(() => Promise.reject(own), [dirty("outside request")]),
    (error) => {
      assert.ok(error instanceof AggregateError);
      assert.equal(error.errors[0], own);
      assert.equal(error.errors[1].message, "outside request");
      return true;
    },
  );
  await assert.rejects(
    () => runGuarded(() => Promise.reject(own), [clean]),
    (e) => e === own,
  );
});

test("a clean journey still fails on a guard failure, and passes with none", async () => {
  await assert.rejects(
    () => runGuarded(async () => {}, [dirty("outside request")]),
    /outside request/u,
  );
  await runGuarded(async () => {}, [clean]);
});

test("park uses viewport minus 2, falls back to (800, 400), and waits for rail", async () => {
  const seen = [];
  const makePage = (viewport, count) => ({
    viewportSize: () => viewport,
    mouse: { move: async (x, y) => seen.push(["move", x, y]) },
    locator: (sel) => ({
      count: async () => count,
      waitFor: async () => seen.push(["wait", sel]),
    }),
  });
  await park(makePage({ width: 1280, height: 720 }, 1));
  await park(makePage(null, 0));
  assert.deepEqual(seen, [
    ["move", 1278, 2],
    ["wait", "nav.cs-rail[data-expanded='false']"],
    ["move", 800, 400],
  ]);
});
