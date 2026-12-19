import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { proofRevision } from "./iq-proof-harness.mjs";

const temporary = await mkdtemp(path.join(os.tmpdir(), "credit-os-proof-harness-"));
after(() => rm(temporary, { recursive: true, force: true }));

test("a tree without git fails with the cause named", async () => {
  const root = await mkdtemp(path.join(temporary, "extracted-"));
  assert.throws(
    () => proofRevision(root),
    (error) => {
      assert.ok(error instanceof Error);
      assert.match(error.message, /needs a git checkout/u);
      assert.ok(error.message.includes(root), "the message names the directory");
      assert.ok(error.cause instanceof Error, "git's own error is kept as the cause");
      return true;
    },
  );
});

test("a git checkout gives its commit", async () => {
  const root = await mkdtemp(path.join(temporary, "repo-"));
  const git = (...args) => execFileSync("git", args, { cwd: root, encoding: "utf8" }).trim();
  git("init", "--quiet");
  git(
    "-c",
    "user.name=proof",
    "-c",
    "user.email=p@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "commit",
    "--quiet",
    "--allow-empty",
    "-m",
    "first",
  );
  assert.equal(proofRevision(root), git("rev-parse", "HEAD"));
});
