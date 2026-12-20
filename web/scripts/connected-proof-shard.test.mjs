import assert from "node:assert/strict";
import { test } from "node:test";
import { parseProofShard } from "./connected-proof.mjs";

test("parseProofShard accepts valid i/n shards and defaults unset to 1/1", () => {
  assert.deepEqual(parseProofShard(undefined), [1, 1]);
  assert.deepEqual(parseProofShard("1/1"), [1, 1]);
  assert.deepEqual(parseProofShard("2/4"), [2, 4]);
  assert.deepEqual(parseProofShard("4/4"), [4, 4]);
});

test("parseProofShard rejects extra segments, whitespace, and non-integer syntax", () => {
  for (const invalid of [
    "",
    "2/4/extra",
    "1/2/",
    " 2/4",
    "2/4 ",
    "2 / 4",
    "0/4",
    "5/4",
    "1/0",
    "1e0/2",
    "+1/2",
    "abc/2",
    "99999999999999999999/99999999999999999999",
  ]) {
    assert.throws(
      () => parseProofShard(invalid),
      /CREDIT_OS_PROOF_SHARD must look like 2\/4/u,
      invalid,
    );
  }
});
