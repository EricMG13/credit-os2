import assert from "node:assert/strict";
import { test } from "node:test";
import {
  judgeFrames,
  option,
  parseChannel,
  parseProofMode,
  summarizeRecords,
} from "./front-proof.mjs";

test("option returns fallback when absent and rejects missing or flag-like values", () => {
  assert.equal(option("channel", "msedge", ["node", "front-proof.mjs"]), "msedge");
  assert.equal(
    option("channel", "msedge", ["node", "front-proof.mjs", "--channel", "chrome"]),
    "chrome",
  );
  assert.equal(
    option("channel", "msedge", ["node", "front-proof.mjs", "--channel=chrome"]),
    "chrome",
  );
  for (const argv of [
    ["node", "front-proof.mjs", "--channel"],
    ["node", "front-proof.mjs", "--channel", ""],
    ["node", "front-proof.mjs", "--channel", "--out", "/tmp/out"],
    ["node", "front-proof.mjs", "--channel="],
  ]) {
    assert.throws(() => option("channel", "msedge", argv), /missing value for --channel/u);
  }
});

test("parseChannel accepts chrome and msedge and rejects unknown channels", () => {
  assert.equal(parseChannel(["node", "front-proof.mjs"]), "msedge");
  assert.equal(parseChannel(["node", "front-proof.mjs", "--channel", "chrome"]), "chrome");
  assert.equal(parseChannel(["node", "front-proof.mjs", "--channel=msedge"]), "msedge");
  for (const argv of [
    ["node", "front-proof.mjs", "--channel", "firefox"],
    ["node", "front-proof.mjs", "--channel=edge"],
  ]) {
    assert.throws(() => parseChannel(argv), /--channel must be chrome or msedge/u);
  }
});

test("proof mode defaults to all checks and only accepts the two explicit splits", () => {
  const command = ["node", "front-proof.mjs"];
  assert.equal(parseProofMode(command), "full");
  assert.equal(parseProofMode([...command, "--mode", "full"]), "full");
  assert.equal(parseProofMode([...command, "--mode", "functional"]), "functional");
  assert.equal(parseProofMode([...command, "--mode=frames"]), "frames");
  assert.throws(
    () => parseProofMode([...command, "--mode", "none"]),
    /Unknown front-page proof mode/u,
  );
});

test("judgeFrames guards empty gaps and marks saturated runners as unjudged", () => {
  assert.deepEqual(judgeFrames([], { load: 0.5, cores: 4 }), { empty: true });

  const judged = judgeFrames([16.5, 16.7, 16.8], { load: 0.5, cores: 4 });
  assert.equal(judged.empty, false);
  assert.equal(judged.judged, true);
  assert.equal(judged.pass, true);
  assert.match(judged.words, /median 16\.7 ms, 95th 16\.8 ms, load 0\.5 on 4 cores/u);

  const saturated = judgeFrames([25, 45, 50], { load: 4.0, cores: 4 });
  assert.equal(saturated.empty, false);
  assert.equal(saturated.judged, false);
  assert.equal(saturated.pass, false);

  const zeroCores = judgeFrames([16.6], { load: 0, cores: 0 });
  assert.equal(zeroCores.empty, false);
  assert.equal(zeroCores.judged, false);
});

test("summarizeRecords excludes unjudged entries from pass counts without failing CI", () => {
  const onlyUnjudgedFail = [
    { viewport: "1440x900", state: "ground", expected: "a", observed: "a", capture: "", ok: true },
    {
      viewport: "1920x1080",
      state: "1920x1080 frames",
      expected: true,
      observed: false,
      capture: "",
      judged: false,
      status: "unjudged",
      ok: null,
    },
  ];
  assert.deepEqual(summarizeRecords(onlyUnjudgedFail), {
    total: 1,
    failedCount: 0,
    unjudgedCount: 1,
    failed: false,
  });

  const withJudgedFail = [
    ...onlyUnjudgedFail,
    {
      viewport: "1440x900",
      state: "errors",
      expected: [],
      observed: ["boom"],
      capture: "",
      ok: false,
    },
  ];
  assert.deepEqual(summarizeRecords(withJudgedFail), {
    total: 2,
    failedCount: 1,
    unjudgedCount: 1,
    failed: true,
  });
});
