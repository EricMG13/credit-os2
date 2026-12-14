import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import { withProofResources } from "./connected-proof.mjs";
import { buildFixture, serveFixture } from "./motion-proof-s14.mjs";

const web = path.resolve(import.meta.dirname, "..");

test("serveFixture serves built assets, real woff2 fonts, normalizes Rollup bodies, and aborts invalid routes", async () => {
  const built = await buildFixture();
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
  const served = await serveFixture(fakePage, endpoint, built);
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
    resources.defer(() => {
      cleanupCalls += 1;
      writeFileSync(${JSON.stringify(markerPath)}, String(cleanupCalls));
    });
    Promise.reject(new Error("boom-unhandled"));
    await new Promise(() => {});
  }),
);
`,
  );

  const childEnv = { ...process.env };
  delete childEnv.NODE_TEST_CONTEXT;

  const started = performance.now();
  const child = spawnSync(process.execPath, ["--test", childTestFile], {
    encoding: "utf8",
    env: childEnv,
    timeout: 10_000,
  });
  const elapsedMs = performance.now() - started;

  assert.equal(child.status, 1, `expected exit 1, got ${child.status}: ${child.stderr}`);
  assert.ok(elapsedMs < 5_000, `expected < 5s exit, took ${Math.round(elapsedMs)}ms`);
  assert.equal(readFileSync(markerPath, "utf8"), "1");
});
