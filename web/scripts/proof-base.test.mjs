import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, mkdir, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { after, test } from "node:test";
import { proofBase, sourceProvenance } from "./source-provenance.mjs";

const temporary = await mkdtemp(path.join(os.tmpdir(), "credit-os-proof-base-"));
after(() => rm(temporary, { recursive: true, force: true }));
const none = {
  base_ref: null,
  base_commit: null,
  base_reason: "no base ref given (CREDIT_OS_PROOF_BASE or GITHUB_BASE_REF)",
};

function git(cwd, ...args) {
  return execFileSync("git", args, { cwd, encoding: "utf8" }).trim();
}

async function repository() {
  const root = await mkdtemp(path.join(temporary, "repo-"));
  git(root, "init", "--quiet", "--initial-branch=main");
  for (const [key, value] of [
    ["user.name", "proof"],
    ["user.email", "proof@example.invalid"],
    ["commit.gpgsign", "false"],
  ])
    git(root, "config", key, value);
  await writeFile(path.join(root, "a.txt"), "base\n");
  git(root, "add", "a.txt");
  git(root, "commit", "--quiet", "-m", "base");
  const fork = git(root, "rev-parse", "HEAD");
  git(root, "switch", "--quiet", "-c", "topic");
  await writeFile(path.join(root, "a.txt"), "topic\n");
  git(root, "commit", "--quiet", "-am", "topic");
  git(root, "switch", "--quiet", "main");
  await writeFile(path.join(root, "b.txt"), "main moves on\n");
  git(root, "add", "b.txt");
  git(root, "commit", "--quiet", "-m", "main");
  const main = git(root, "rev-parse", "HEAD");
  git(root, "update-ref", "refs/remotes/origin/main", main);
  git(root, "switch", "--quiet", "topic");
  return { root, fork, main, source: await sourceProvenance(root) };
}

test("with no base named, the base is unknown and the reason says why", async () => {
  const { root, source } = await repository();
  assert.deepEqual(proofBase(root, source, {}), none);
  assert.deepEqual(proofBase(root, source, { GITHUB_BASE_REF: "" }), none);
  assert.deepEqual(
    proofBase(root, source, { CREDIT_OS_PROOF_BASE: "", GITHUB_BASE_REF: "" }),
    none,
  );
});

test("a source without git records an unknown base, and refuses a named one", async () => {
  const root = path.join(temporary, "extracted");
  await mkdir(path.join(root, "web"), { recursive: true });
  const source = await sourceProvenance(root);
  assert.equal(source.git_commit, null);
  assert.deepEqual(proofBase(root, source, {}), none);
  assert.throws(
    () => proofBase(root, source, { CREDIT_OS_PROOF_BASE: "main" }),
    /Cannot resolve the proof base "main"/u,
  );
  assert.throws(
    () => proofBase(root, source, { GITHUB_BASE_REF: "main" }),
    /Cannot resolve the proof base "origin\/main"/u,
  );
});

test("GITHUB_BASE_REF gives the merge base with origin/<ref>, not its tip", async () => {
  const { root, fork, main, source } = await repository();
  assert.notEqual(fork, main);
  assert.deepEqual(proofBase(root, source, { CREDIT_OS_PROOF_BASE: "", GITHUB_BASE_REF: "main" }), {
    base_ref: "origin/main",
    base_commit: fork,
    base_reason: "merge base of the source commit with GITHUB_BASE_REF",
  });
});

test("CREDIT_OS_PROOF_BASE gives the merge base with the named ref and wins", async () => {
  const { root, fork, source } = await repository();
  const reason = "merge base of the source commit with CREDIT_OS_PROOF_BASE";
  for (const ref of ["origin/main", "main", fork])
    for (const extra of [{}, { GITHUB_BASE_REF: "gone" }, { GITHUB_BASE_REF: "" }])
      assert.deepEqual(proofBase(root, source, { CREDIT_OS_PROOF_BASE: ref, ...extra }), {
        base_ref: ref,
        base_commit: fork,
        base_reason: reason,
      });
});

test("a named base git cannot resolve fails the proof", async () => {
  const { root, source } = await repository();
  for (const env of [
    { CREDIT_OS_PROOF_BASE: "origin/iq/all" },
    { CREDIT_OS_PROOF_BASE: "--all" },
    { CREDIT_OS_PROOF_BASE: "--octopus" },
    { CREDIT_OS_PROOF_BASE: "--independent" },
    { GITHUB_BASE_REF: "gone" },
    { GITHUB_BASE_REF: "--all" },
  ])
    assert.throws(
      () => proofBase(root, source, env),
      /Cannot resolve the proof base/u,
      JSON.stringify(env),
    );
});

test("a 40-hex SHA works as CREDIT_OS_PROOF_BASE, as a merge-queue run names its base", async () => {
  const { root, fork, main, source } = await repository();
  assert.match(main, /^[0-9a-f]{40}$/u);
  assert.deepEqual(proofBase(root, source, { CREDIT_OS_PROOF_BASE: main, GITHUB_BASE_REF: "" }), {
    base_ref: main,
    base_commit: fork,
    base_reason: "merge base of the source commit with CREDIT_OS_PROOF_BASE",
  });
});

test("a ref that does not resolve and one with no shared history fail with different messages", async () => {
  const { root, source } = await repository();
  git(root, "switch", "--quiet", "--orphan", "unrelated");
  await writeFile(path.join(root, "c.txt"), "unrelated\n");
  git(root, "add", "c.txt");
  git(root, "commit", "--quiet", "-m", "unrelated");
  assert.throws(
    () => proofBase(root, source, { CREDIT_OS_PROOF_BASE: "unrelated" }),
    (error) => {
      assert.match(error.message, /shares no history with the source commit/u);
      assert.doesNotMatch(error.message, /Cannot resolve the proof base/u);
      assert.ok(error.message.includes(source.git_commit));
      return true;
    },
  );
  assert.throws(
    () => proofBase(root, source, { CREDIT_OS_PROOF_BASE: "gone" }),
    (error) => {
      assert.match(error.message, /Cannot resolve the proof base "gone"/u);
      assert.match(error.message, /does not resolve/u);
      assert.match(error.message, /unknown revision|bad revision|Needed a single revision/iu);
      assert.doesNotMatch(error.message, /shares no history/u);
      return true;
    },
  );
});
