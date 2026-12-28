import assert from "node:assert/strict";

// CREDIT_OS_PROOF_SHARD="i/n" runs every n-th test (round-robin by registration order). Each test
// starts its own service and browser, so the tests share no state; unset runs all of them.
export function parseProofShard(raw = process.env.CREDIT_OS_PROOF_SHARD) {
  const value = raw ?? "1/1";
  assert.match(value, /^\d+\/\d+$/u, "CREDIT_OS_PROOF_SHARD must look like 2/4");
  const [shardIndex, shardCount] = value.split("/").map(Number);
  assert.ok(
    Number.isSafeInteger(shardIndex) &&
      Number.isSafeInteger(shardCount) &&
      shardIndex >= 1 &&
      shardIndex <= shardCount,
    "CREDIT_OS_PROOF_SHARD must look like 2/4",
  );
  return [shardIndex, shardCount];
}
