import assert from "node:assert/strict";
import { test } from "node:test";
import { runGuarded } from "./iq-proof-steps.mjs";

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
