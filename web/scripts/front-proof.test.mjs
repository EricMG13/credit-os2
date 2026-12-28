import assert from "node:assert/strict";
import { test } from "node:test";
import {
  isL4Renderer,
  judgeFrames,
  option,
  parseChannel,
  parseProofMode,
  sanitizeRenderer,
  softwareRenderer,
  summarizeRecords,
} from "./front-proof.mjs";

const L4 = "ANGLE (NVIDIA, Vulkan 1.3.277 (NVIDIA L4 (0x000027B8)), NVIDIA)";
const SWIFTSHADER =
  "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)";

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

  const judged = judgeFrames([16.5, 16.7, 16.8], { load: 0.5, cores: 4, renderer: L4 });
  assert.equal(judged.empty, false);
  assert.equal(judged.judged, true);
  assert.equal(judged.pass, true);
  assert.match(judged.words, /median 16\.7 ms, 95th 16\.8 ms, load 0\.5 on 4 cores/u);

  const saturated = judgeFrames([25, 45, 50], { load: 4.0, cores: 4, renderer: L4 });
  assert.equal(saturated.empty, false);
  assert.equal(saturated.judged, false);
  assert.equal(saturated.pass, false);

  const zeroCores = judgeFrames([16.6], { load: 0, cores: 0, renderer: L4 });
  assert.equal(zeroCores.empty, false);
  assert.equal(zeroCores.judged, false);
});

test("judgeFrames judges frame time only on a hardware WebGL renderer (D1555)", () => {
  const slow = [300, 300, 316.7];
  const software = judgeFrames(slow, { load: 2.4, cores: 4, renderer: SWIFTSHADER });
  assert.equal(software.empty, false);
  assert.equal(software.judged, false);
  assert.equal(software.pass, false);
  assert.match(software.words, /software renderer \(ANGLE \(Google, Vulkan 1\.3\.0 \(SwiftShader/u);

  const llvmpipe = judgeFrames(slow, {
    load: 2.4,
    cores: 4,
    renderer: "llvmpipe (LLVM 15.0.7, 256 bits)",
  });
  assert.equal(llvmpipe.judged, false);

  const slowHardware = judgeFrames(slow, { load: 2.4, cores: 4, renderer: L4 });
  assert.equal(slowHardware.judged, true);
  assert.equal(slowHardware.pass, false);

  const fastHardware = judgeFrames([16.5, 16.7, 16.8], { load: 0.5, cores: 4, renderer: L4 });
  assert.equal(fastHardware.judged, true);
  assert.equal(fastHardware.pass, true);

  const apple = judgeFrames([16.7, 17.2, 35], {
    load: 0.5,
    cores: 4,
    renderer: "ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)",
  });
  assert.equal(apple.judged, true);
  assert.equal(apple.pass, false);

  const unknown = judgeFrames([16.7], { load: 0.5, cores: 4 });
  assert.equal(unknown.judged, false);
  assert.match(unknown.words, /renderer unknown/u);

  for (const blank of ["", "   ", "\u009b\u202e\u2066 ", null]) {
    const result = judgeFrames([16.7], { load: 0.5, cores: 4, renderer: blank });
    assert.equal(result.judged, false);
    assert.match(result.words, /renderer unknown/u);
  }

  const busy = judgeFrames([16.7], { load: 4, cores: 4, renderer: L4 });
  assert.equal(busy.judged, false);
});

test("softwareRenderer recognises software rasterisers only", () => {
  assert.equal(softwareRenderer(SWIFTSHADER), true);
  assert.equal(softwareRenderer("llvmpipe (LLVM 15.0.7, 256 bits)"), true);
  assert.equal(softwareRenderer("Microsoft Basic Render Driver"), true);
  assert.equal(softwareRenderer("Apple Software Renderer"), true);
  assert.equal(
    softwareRenderer("ANGLE (Apple, ANGLE Metal Renderer: Apple M3, Unspecified Version)"),
    false,
  );
  assert.equal(softwareRenderer(L4), false);
  assert.equal(softwareRenderer(""), false);
  assert.equal(softwareRenderer("   "), false);
  assert.equal(softwareRenderer(null), false);
  assert.equal(softwareRenderer(undefined), false);
});

test("isL4Renderer rejects software renderers and sanitizeRenderer strips control chars", () => {
  assert.equal(isL4Renderer(L4), true);
  assert.equal(
    isL4Renderer("ANGLE (Google, Vulkan 1.3.0 (SwiftShader NVIDIA L4), SwiftShader driver)"),
    false,
  );
  assert.equal(isL4Renderer(""), false);
  assert.equal(isL4Renderer("   "), false);
  assert.equal(isL4Renderer(null), false);

  assert.equal(sanitizeRenderer("ANGLE\n\r\u001b[31m L4\u007f"), "ANGLE[31m L4");
  assert.equal(sanitizeRenderer("ANGLE\u009b[31m \u202aL4\u202e\u2066!\u2069"), "ANGLE[31m L4!");
  assert.equal(sanitizeRenderer(null), null);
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
