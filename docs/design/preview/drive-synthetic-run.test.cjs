// Answer key for drive-synthetic-run.cjs: it must find Playwright through test-browser.cjs
// (resolved from web/) with no NODE_PATH. The origin is a closed port, so the drive may fail
// to connect, but never because the module cannot be found.
const test = require("node:test");
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const path = require("node:path");

const DRIVE = path.join(__dirname, "drive-synthetic-run.cjs");

test("the drive resolves Playwright without NODE_PATH", () => {
  const env = { ...process.env, PREVIEW_ORIGIN: "http://127.0.0.1:9" };
  delete env.NODE_PATH;
  const r = spawnSync(process.execPath, [DRIVE], {
    env,
    encoding: "utf8",
    timeout: 120000,
  });
  assert.doesNotMatch(r.stderr, /Cannot find module/);
});
