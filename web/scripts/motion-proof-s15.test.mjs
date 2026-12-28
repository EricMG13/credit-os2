import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import { withProofResources } from "./connected-proof.mjs";
import { fixtureBuild, serveFixture } from "./motion-proof-s15.mjs";

const web = path.resolve(import.meta.dirname, "..");

async function invokeRoute(handler, address) {
  let fulfilled = null;
  let aborted = null;
  await handler({
    request: () => ({ url: () => address }),
    fulfill: (reply) => {
      fulfilled = reply;
    },
    abort: async (reason) => {
      aborted = reason;
    },
  });
  return { fulfilled, aborted };
}

test(
  "serveFixture serves built assets and CSS-referenced fonts, and records missing URLs synchronously",
  { timeout: 15_000 },
  async () => {
    const built = await fixtureBuild();
    const script = built.output.find((file) => file.type === "chunk" && file.isEntry);
    const css = built.output.find((file) => file.fileName.endsWith(".css"));
    assert.ok(script && css, "Expected built script chunk and CSS asset");

    const cssText =
      typeof css.source === "string" ? css.source : Buffer.from(css.source).toString();
    const referencedUrls = Array.from(
      new Set(
        Array.from(cssText.matchAll(/url\(["']?(\/__proof-s15\/[^)"'\s]+)["']?\)/gu), (m) => m[1]),
      ),
    );
    assert.ok(
      referencedUrls.includes("/__proof-s15/fonts/Geist-Regular.woff2"),
      `Expected /__proof-s15/fonts/Geist-Regular.woff2 in CSS URLs: ${JSON.stringify(referencedUrls)}`,
    );

    let capturedPattern;
    let capturedHandler;
    const fakePage = {
      route(pattern, handler) {
        capturedPattern = pattern;
        capturedHandler = handler;
      },
    };
    const endpoint = "http://127.0.0.1:41234";
    const served = await serveFixture(fakePage, endpoint, built);
    assert.equal(served.url, `${endpoint}/__proof-s15/`);
    assert.equal(capturedPattern, `${endpoint}/__proof-s15/**`);
    assert.equal(typeof capturedHandler, "function");
    assert.equal(typeof served.assertServed, "function");

    const htmlReply = await invokeRoute(capturedHandler, `${endpoint}/__proof-s15/`);
    assert.equal(htmlReply.aborted, null);
    assert.equal(htmlReply.fulfilled?.contentType, "text/html");
    assert.equal(htmlReply.fulfilled?.body, built.html);

    const jsReply = await invokeRoute(
      capturedHandler,
      `${endpoint}/__proof-s15/${script.fileName}`,
    );
    assert.equal(jsReply.aborted, null);
    assert.equal(jsReply.fulfilled?.contentType, "text/javascript");
    assert.equal(jsReply.fulfilled?.body, script.code);

    const cssReply = await invokeRoute(capturedHandler, `${endpoint}/__proof-s15/${css.fileName}`);
    assert.equal(cssReply.aborted, null);
    assert.equal(cssReply.fulfilled?.contentType, "text/css");

    for (const fontPath of referencedUrls) {
      assert.match(fontPath, /^\/__proof-s15\/fonts\/[^/]+\.woff2$/u);
      const fontReply = await invokeRoute(capturedHandler, `${endpoint}${fontPath}`);
      assert.equal(fontReply.aborted, null, `${fontPath}: must not abort`);
      assert.equal(fontReply.fulfilled?.contentType, "font/woff2", `${fontPath}: contentType`);
      const expectedBytes = await readFile(
        path.join(web, "public", "fonts", path.basename(fontPath)),
      );
      assert.ok(Buffer.isBuffer(fontReply.fulfilled?.body), `${fontPath}: body must be Buffer`);
      assert.equal(
        Buffer.compare(fontReply.fulfilled.body, expectedBytes),
        0,
        `${fontPath}: exact font bytes`,
      );
    }

    served.assertServed();

    const unhandled = [];
    const onUnhandled = (reason) => unhandled.push(reason);
    process.on("unhandledRejection", onUnhandled);
    try {
      const missingUrl = `${endpoint}/__proof-s15/missing.woff2`;
      const missingReply = await invokeRoute(capturedHandler, missingUrl);
      assert.equal(missingReply.fulfilled, null);
      assert.equal(missingReply.aborted, "failed");
      assert.deepEqual(unhandled, []);
      assert.throws(
        () => served.assertServed(),
        (error) => error instanceof Error && error.message.includes(missingUrl),
      );
    } finally {
      process.off("unhandledRejection", onUnhandled);
    }

    let traversalHandler;
    const traversalServed = await serveFixture(
      {
        route(_pattern, handler) {
          traversalHandler = handler;
        },
      },
      endpoint,
      built,
    );
    const traversalUrl = `${endpoint}/__proof-s15/fonts/..%2fOFL-Geist.txt`;
    const traversalReply = await invokeRoute(traversalHandler, traversalUrl);
    assert.equal(traversalReply.fulfilled, null);
    assert.equal(traversalReply.aborted, "failed");
    assert.throws(
      () => traversalServed.assertServed(),
      (error) => error instanceof Error && error.message.includes(traversalUrl),
    );
  },
);

test("withProofResources disposes registered resources once on normal completion and synchronous throw", async (t) => {
  let completedCalls = 0;
  await t.test("normal completion", async (sub) => {
    const value = await withProofResources(sub, async (resources) => {
      resources.defer(() => {
        completedCalls += 1;
      });
      return 42;
    });
    assert.equal(value, 42);
  });
  assert.equal(completedCalls, 1);

  let failedCalls = 0;
  await t.test("rejected callback", async (sub) => {
    await assert.rejects(
      () =>
        withProofResources(sub, async (resources) => {
          resources.defer(() => {
            failedCalls += 1;
          });
          throw new Error("expected failure");
        }),
      /expected failure/u,
    );
  });
  assert.equal(failedCalls, 1);
});

test(
  "withProofResources disposes registered resources once even on unhandledRejection without hanging",
  { timeout: 10_000 },
  () => {
    const tmpDir = mkdtempSync(path.join(os.tmpdir(), "s15-fix2-"));
    try {
      const countFile = path.join(tmpDir, "cleanup-count.txt");
      const childTest = path.join(tmpDir, "unhandled.test.mjs");
      const connectedProofUrl = pathToFileURL(
        path.join(import.meta.dirname, "connected-proof.mjs"),
      ).href;
      writeFileSync(
        childTest,
        [
          'import { writeFileSync } from "node:fs";',
          'import { test } from "node:test";',
          `import { withProofResources } from ${JSON.stringify(connectedProofUrl)};`,
          "let cleanupCalls = 0;",
          'test("unhandled rejection triggers t.after cleanup", async (t) => {',
          "  await withProofResources(t, async (resources) => {",
          "    resources.defer(async () => {",
          "      cleanupCalls += 1;",
          `      writeFileSync(${JSON.stringify(countFile)}, String(cleanupCalls));`,
          "    });",
          '    Promise.reject(new Error("simulated route rejection"));',
          "    await new Promise(() => {});",
          "  });",
          "});",
          "",
        ].join("\n"),
      );

      const childEnv = { ...process.env };
      delete childEnv.NODE_TEST_CONTEXT;
      delete childEnv.NODE_TEST_WORKER_ID;

      const startedAt = Date.now();
      const result = spawnSync(process.execPath, ["--test", childTest], {
        encoding: "utf8",
        env: childEnv,
        timeout: 10_000,
      });
      const elapsedMs = Date.now() - startedAt;

      assert.equal(result.error, undefined, `Child process errored: ${result.error?.message}`);
      assert.equal(
        result.status,
        1,
        `Expected exit 1, got ${result.status}:\n${result.stdout}\n${result.stderr}`,
      );
      assert.ok(elapsedMs < 5_000, `Expected child test to exit in < 5s, took ${elapsedMs}ms`);
      assert.equal(Number(readFileSync(countFile, "utf8")), 1);
    } finally {
      rmSync(tmpDir, { recursive: true, force: true });
    }
  },
);
