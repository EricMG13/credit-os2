import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import { withProofResources } from "./connected-proof.mjs";
import {
  buildChartFixture,
  rightInset,
  serveChartFixture,
  watchMount,
} from "./motion-proof-s14.mjs";

const web = path.resolve(import.meta.dirname, "..");

test("serveFixture serves built assets, real woff2 fonts, normalizes Rollup bodies, and aborts invalid routes", async () => {
  const built = await buildChartFixture();
  const cssEntry = [...built.files.entries()].find(([name]) => name.endsWith(".css"));
  const jsEntry = [...built.files.entries()].find(
    ([name, item]) => item.type === "chunk" && item.isEntry && name.endsWith(".js"),
  );
  assert.ok(cssEntry && jsEntry, "S14 fixture emits CSS and JS entry assets");

  const [cssName, cssFile] = cssEntry;
  const [jsName] = jsEntry;
  const cssText =
    typeof cssFile.source === "string"
      ? cssFile.source
      : Buffer.from(cssFile.source).toString("utf8");
  const fontRefs = [
    ...new Set(
      [...cssText.matchAll(/url\(\s*["']?\.\.\/fonts\/([^"')?#]+)["']?\s*\)/gu)].map(
        (match) => match[1],
      ),
    ),
  ];
  assert.ok(fontRefs.includes("Geist-Regular.woff2"), "CSS references Geist-Regular.woff2");
  assert.ok(fontRefs.length >= 5, `expected all font faces in CSS, got ${fontRefs.join(", ")}`);

  // Simulate a non-Buffer Uint8Array asset from Rollup to verify Buffer.from normalization.
  built.files.set("assets/raw-bytes.js", {
    type: "asset",
    source: new Uint8Array(Buffer.from("export const ok = true;\n")),
  });

  let capturedPattern;
  let capturedHandler;
  const fakePage = {
    async route(pattern, handler) {
      capturedPattern = pattern;
      capturedHandler = handler;
    },
  };

  const endpoint = "http://127.0.0.1:41234";
  const served = await serveChartFixture(fakePage, endpoint, built);
  assert.equal(served.url.href, "http://127.0.0.1:41234/__motion-proof-s14/");
  assert.equal(capturedPattern, "http://127.0.0.1:41234/__motion-proof-s14/**");
  assert.equal(typeof capturedHandler, "function");
  assert.equal(typeof served.assertServed, "function");

  const unhandled = [];
  const onUnhandled = (reason) => unhandled.push(reason);
  process.on("unhandledRejection", onUnhandled);
  try {
    async function dispatch(requestUrl) {
      let fulfilled = null;
      let aborted = null;
      await capturedHandler({
        request: () => ({ url: () => requestUrl }),
        async fulfill(payload) {
          fulfilled = payload;
        },
        async abort(reason) {
          aborted = reason;
        },
      });
      await new Promise((resolve) => setImmediate(resolve));
      return { fulfilled, aborted };
    }

    const htmlRes = await dispatch("http://127.0.0.1:41234/__motion-proof-s14/");
    assert.equal(htmlRes.aborted, null);
    assert.equal(htmlRes.fulfilled.contentType, "text/html");
    assert.equal(typeof htmlRes.fulfilled.body, "string");
    assert.equal(htmlRes.fulfilled.body, built.html);

    const jsRes = await dispatch(`http://127.0.0.1:41234/__motion-proof-s14/${jsName}`);
    assert.equal(jsRes.aborted, null);
    assert.equal(jsRes.fulfilled.contentType, "text/javascript");
    assert.equal(typeof jsRes.fulfilled.body, "string");

    const cssRes = await dispatch(`http://127.0.0.1:41234/__motion-proof-s14/${cssName}`);
    assert.equal(cssRes.aborted, null);
    assert.equal(cssRes.fulfilled.contentType, "text/css");
    assert.ok(
      typeof cssRes.fulfilled.body === "string" || Buffer.isBuffer(cssRes.fulfilled.body),
      "CSS body must be string or Buffer",
    );

    const themeRes = await dispatch(
      "http://127.0.0.1:41234/__motion-proof-s14/assets/theme-init.js",
    );
    assert.equal(themeRes.aborted, null);
    assert.equal(themeRes.fulfilled.contentType, "text/javascript");
    assert.ok(
      typeof themeRes.fulfilled.body === "string" || Buffer.isBuffer(themeRes.fulfilled.body),
      "theme-init.js body must be string or Buffer",
    );

    const rawBytesRes = await dispatch(
      "http://127.0.0.1:41234/__motion-proof-s14/assets/raw-bytes.js",
    );
    assert.equal(rawBytesRes.aborted, null);
    assert.equal(rawBytesRes.fulfilled.contentType, "text/javascript");
    assert.equal(Buffer.isBuffer(rawBytesRes.fulfilled.body), true);

    for (const fontFile of fontRefs) {
      const fontRes = await dispatch(`http://127.0.0.1:41234/__motion-proof-s14/fonts/${fontFile}`);
      assert.equal(fontRes.aborted, null, `${fontFile} should fulfill without abort`);
      assert.equal(fontRes.fulfilled.contentType, "font/woff2");
      const expected = readFileSync(path.join(web, "public", "fonts", fontFile));
      const actual = Buffer.isBuffer(fontRes.fulfilled.body)
        ? fontRes.fulfilled.body
        : Buffer.from(fontRes.fulfilled.body);
      assert.equal(
        Buffer.compare(actual, expected),
        0,
        `${fontFile} matches public/fonts byte-for-byte`,
      );
    }

    assert.doesNotThrow(() => served.assertServed());

    const missing = await dispatch("http://127.0.0.1:41234/__motion-proof-s14/missing.woff2");
    assert.equal(missing.fulfilled, null);
    assert.equal(missing.aborted, "failed");

    const traversal = await dispatch(
      "http://127.0.0.1:41234/__motion-proof-s14/fonts/..%2fOFL-Geist.txt",
    );
    assert.equal(traversal.fulfilled, null);
    assert.equal(traversal.aborted, "failed");

    assert.deepEqual(unhandled, [], "route failures must not emit unhandledRejection");
    assert.throws(
      () => served.assertServed(),
      (error) =>
        error instanceof Error &&
        error.message.includes("missing.woff2") &&
        error.message.includes("OFL-Geist.txt"),
    );
  } finally {
    process.off("unhandledRejection", onUnhandled);
  }
});

test("withProofResources disposes once on normal completion, rejection, and unhandledRejection", async (t) => {
  {
    let cleanupCalls = 0;
    const afterCallbacks = [];
    const fakeT = { after: (fn) => afterCallbacks.push(fn) };
    const value = await withProofResources(fakeT, async (resources) => {
      resources.defer(() => {
        cleanupCalls += 1;
      });
      return "ok";
    });
    assert.equal(value, "ok");
    assert.equal(cleanupCalls, 1);
    assert.equal(afterCallbacks.length, 1);
    await afterCallbacks[0]();
    assert.equal(cleanupCalls, 1);
  }

  {
    let cleanupCalls = 0;
    const afterCallbacks = [];
    const fakeT = { after: (fn) => afterCallbacks.push(fn) };
    await assert.rejects(
      () =>
        withProofResources(fakeT, async (resources) => {
          resources.defer(() => {
            cleanupCalls += 1;
          });
          throw new Error("rejected-callback");
        }),
      /rejected-callback/u,
    );
    assert.equal(cleanupCalls, 1);
    await afterCallbacks[0]();
    assert.equal(cleanupCalls, 1);
  }

  const workDir = mkdtempSync(path.join(tmpdir(), "s14-proof-resources-"));
  t.after(() => rmSync(workDir, { recursive: true, force: true }));
  const markerPath = path.join(workDir, "cleanup-count.txt");
  const childTestFile = path.join(workDir, "unhandled-child.test.mjs");
  const connectedProofUrl = pathToFileURL(
    path.resolve(import.meta.dirname, "connected-proof.mjs"),
  ).href;

  writeFileSync(
    childTestFile,
    `import { writeFileSync } from "node:fs";
import { test } from "node:test";
import { withProofResources } from ${JSON.stringify(connectedProofUrl)};

let cleanupCalls = 0;

test("unhandledRejection disposes resources once", (t) =>
  withProofResources(t, async (resources) => {
    let rejectAt = 0;
    resources.defer(() => {
      cleanupCalls += 1;
      writeFileSync(
        ${JSON.stringify(markerPath)},
        JSON.stringify({ cleanupCalls, disposeMs: Math.round(performance.now() - rejectAt) }),
      );
    });
    rejectAt = performance.now();
    Promise.reject(new Error("boom-unhandled"));
    await new Promise(() => {});
  }),
);
`,
  );

  const childEnv = { ...process.env };
  delete childEnv.NODE_TEST_CONTEXT;

  const child = spawnSync(process.execPath, ["--test", childTestFile], {
    encoding: "utf8",
    env: childEnv,
    timeout: 15_000,
  });

  assert.equal(
    child.signal,
    null,
    `expected clean exit without signal, got ${child.signal}: ${child.stderr}`,
  );
  assert.equal(child.status, 1, `expected exit 1, got ${child.status}: ${child.stderr}`);
  const marker = JSON.parse(readFileSync(markerPath, "utf8"));
  assert.equal(marker.cleanupCalls, 1);
  assert.ok(
    marker.disposeMs >= 0 && marker.disposeMs < 2_000,
    `expected < 2s disposal after unhandledRejection, took ${marker.disposeMs}ms`,
  );
});

test("watchMount keeps NativeAnimationExtended paused after synchronous startTime and stale finish macrotasks", async () => {
  const globalNames = ["Element", "MutationObserver", "document", "window"];
  const saved = new Map(
    globalNames.map((name) => [name, Object.getOwnPropertyDescriptor(globalThis, name)]),
  );
  const timers = [];

  try {
    function runScenario({ staleFinish = false, cancelSync = false } = {}) {
      const motionNode = {};
      const plotNode = {
        closest(selector) {
          return selector === "[data-motion]" ? motionNode : null;
        },
      };
      let startTime = null;
      let cancelCalls = 0;
      let pauseCalls = 0;
      const animation = {
        playState: "running",
        pending: false,
        currentTime: 0,
        onfinish: null,
        effect: {
          getKeyframes: () => [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)" }],
          getTiming: () => ({
            duration: 200,
            delay: 0,
            endDelay: 0,
            iterations: 1,
            easing: "cubic-bezier(0.22, 1, 0.36, 1)",
          }),
          getComputedTiming: () => ({ duration: 200 }),
        },
        get startTime() {
          return startTime;
        },
        set startTime(value) {
          startTime = value;
          if (staleFinish) {
            // SwiftShader stall: stale startTime immediately finishes the effect and queues onfinish.
            animation.playState = "finished";
            animation.currentTime = 200;
            const timer = setTimeout(() => {
              animation.onfinish?.();
            }, 0);
            timers.push(timer);
          } else if (animation.playState === "paused") {
            // Per WAAPI, assigning startTime on a paused animation unpauses it back to running.
            animation.playState = "running";
          }
        },
        pause() {
          pauseCalls += 1;
          animation.playState = "paused";
        },
        cancel() {
          cancelCalls += 1;
          animation.playState = "idle";
          animation.currentTime = null;
        },
      };

      globalThis.Element = {
        prototype: {
          animate() {
            return animation;
          },
        },
      };
      globalThis.MutationObserver = class {
        observe() {}
        disconnect() {}
      };
      globalThis.document = {
        querySelector(selector) {
          return selector === "#s14-mid-plot" ? plotNode : null;
        },
      };
      globalThis.window = {};

      watchMount({
        selector: "#s14-swap-plot",
        kind: "chart",
        pauseSelector: "#s14-mid-plot",
      });

      // Simulate NativeAnimationExtended: animate(), attach onfinish, then set startTime synchronously.
      const returned = globalThis.Element.prototype.animate.call(
        motionNode,
        [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)" }],
        { duration: 200 },
      );
      returned.onfinish = () => {
        returned.cancel();
      };
      if (cancelSync) {
        returned.cancel();
      } else {
        returned.startTime = staleFinish ? 500 : 1000;
      }

      return {
        animation: returned,
        motionNode,
        getStats: () => ({ cancelCalls, pauseCalls, windowObj: globalThis.window }),
      };
    }

    // Subcase 1: NativeAnimationExtended sets startTime synchronously after element.animate() returns.
    const normal = runScenario();
    await new Promise((resolve) => queueMicrotask(resolve));
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(normal.animation.playState, "paused");
    assert.equal(normal.animation.currentTime, 100);
    assert.equal(normal.getStats().cancelCalls, 0);
    assert.deepEqual(normal.getStats().windowObj.s14Paused, {
      node: normal.motionNode,
      animation: normal.animation,
    });

    // Subcase 2: SwiftShader stall — stale startTime transitions playState to "finished" and queues onfinish.
    const stalled = runScenario({ staleFinish: true });
    await new Promise((resolve) => queueMicrotask(resolve));
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(stalled.animation.onfinish, null);
    assert.equal(stalled.animation.playState, "paused");
    assert.equal(stalled.animation.currentTime, 100);
    assert.equal(stalled.getStats().cancelCalls, 0);
    assert.deepEqual(stalled.getStats().windowObj.s14Paused, {
      node: stalled.motionNode,
      animation: stalled.animation,
    });

    // Subcase 3: Synchronous cancel before microtask leaves animation idle without pausing.
    const canceled = runScenario({ cancelSync: true });
    await new Promise((resolve) => queueMicrotask(resolve));
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(canceled.animation.playState, "idle");
    assert.equal(canceled.getStats().pauseCalls, 0);
    assert.equal(canceled.getStats().windowObj.s14Paused, undefined);
  } finally {
    for (const timer of timers) clearTimeout(timer);
    for (const name of globalNames) {
      const descriptor = saved.get(name);
      if (descriptor) {
        Object.defineProperty(globalThis, name, descriptor);
      } else {
        Reflect.deleteProperty(globalThis, name);
      }
    }
  }
});

test("rightInset reads every CSS number serialisation of the right edge and still rejects malformed values", () => {
  assert.equal(rightInset("none"), 0);
  assert.equal(rightInset("inset(0% 100% 0% 0%)"), 100);
  assert.equal(rightInset("inset(0% 42.5% 0% 0%)"), 42.5);
  assert.equal(rightInset("inset(0% 3.33521e-05% 0% 0%)"), 3.33521e-5);
  assert.equal(rightInset("inset(0% 1E+2% 0% 0%)"), 100);
  for (const bad of [
    "inset(0% e-05% 0% 0%)",
    "inset(0% 3.3e% 0% 0%)",
    "inset(0% 12px 0% 0%)",
    "inset(0% -5% 0% 0%)",
    "inset(0% NaN% 0% 0%)",
    "inset(0% 5% 3% 0%)",
    "circle(50%)",
    "",
  ]) {
    assert.throws(() => rightInset(bad), assert.AssertionError, bad);
  }
});
