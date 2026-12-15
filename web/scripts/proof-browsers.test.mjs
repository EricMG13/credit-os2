import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { proofBrowsers } from "./proof-browsers.mjs";

test("a proof drives both branded browsers unless one is named", () => {
  assert.deepEqual(proofBrowsers({}), ["chrome", "msedge"]);
  assert.deepEqual(proofBrowsers({ CREDIT_OS_PROOF_BROWSER: "chrome" }), ["chrome"]);
  assert.deepEqual(proofBrowsers({ CREDIT_OS_PROOF_BROWSER: "msedge" }), ["msedge"]);
});

test("an unknown or empty browser name is rejected", () => {
  for (const name of ["", "firefox", "edge", "Chrome", "chrome,msedge"])
    assert.throws(() => proofBrowsers({ CREDIT_OS_PROOF_BROWSER: name }), {
      message: `CREDIT_OS_PROOF_BROWSER must be chrome or msedge, not ${JSON.stringify(name)}`,
    });
});

for (const script of ["connected-proof.mjs", "dev-dashboard-proof.mjs"])
  test(`${script} refuses an unknown browser name before it starts`, () => {
    const result = spawnSync(process.execPath, [path.join(import.meta.dirname, script)], {
      env: { ...process.env, CREDIT_OS_PROOF_BROWSER: "firefox" },
      encoding: "utf8",
      timeout: 60000,
    });
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /CREDIT_OS_PROOF_BROWSER must be chrome or msedge, not "firefox"/u);
  });
