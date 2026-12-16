import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";

const [recordPath, channel] = process.argv.slice(2);
const proof = JSON.parse(await readFile(recordPath, "utf8"));
assert.equal(proof.commit, execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim());
assert.ok(proof.browser.startsWith(`${channel} `));
assert.equal(proof.built, "from source");
const places = ["sign-in", "introduction", "information flow", "AI"];
for (const place of places) {
  const frame = proof.records.find((row) => row.state.startsWith(`${place}: 1920x1080 frames: median `));
  const live = proof.records.find((row) => row.state.startsWith(`frames (${place}): WebGL buffers `));
  assert.ok(live?.ok, `Missing valid WebGL draw evidence for ${place}`);
  assert.ok(frame, `Missing timing result for ${place}`);
  console.log(frame.state);
  assert.notEqual(frame.judged, false, `Timing sample was unjudged for ${place}`);
  assert.equal(frame.ok, true, `Timing budget failed for ${place}`);
}
const still = proof.records.filter(
  (row) => row.state.startsWith("explainer no-webgl: ") && row.state.endsWith("pixels change over 500 ms"),
);
assert.equal(still.length, 30, "Expected both viewports and all no-WebGL still captures");
for (const row of still) assert.equal(row.ok, true, row.state);
