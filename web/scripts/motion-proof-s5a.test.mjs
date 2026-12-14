import assert from "node:assert/strict";
import { test } from "node:test";
import { adminFixture } from "./motion-proof-s5a.mjs";

async function runSettingsRoute(html) {
  const routes = new Map();
  const page = {
    route(url, handler) {
      routes.set(url, handler);
    },
  };
  const settingsUrl = await adminFixture(page, "http://127.0.0.1:4173");
  const handler = routes.get(settingsUrl);
  assert.ok(handler, "adminFixture must register the /settings?s5a=admin route");

  let fulfilled;
  await handler({
    async fetch() {
      return {
        ok: () => true,
        text: async () => html,
        headers: () => ({ "content-length": "123", "content-type": "text/html" }),
      };
    },
    async fulfill(payload) {
      fulfilled = payload;
    },
  });
  return fulfilled;
}

test("adminFixture rewrites credit-os-mode from synthetic to live and sets credit-os-sign-in to on", async () => {
  const baseHtml =
    '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="style-src \'self\';" /><meta name="credit-os-mode" content="synthetic"></head><body></body></html>';
  const fulfilled = await runSettingsRoute(baseHtml);

  assert.doesNotMatch(fulfilled.body, /name="credit-os-mode"\s+content="synthetic"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-mode"\s+content="live"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-sign-in"\s+content="on"/u);
  assert.equal("content-length" in fulfilled.headers, false);
});

test("adminFixture replaces existing credit-os-sign-in=off and synthetic mode", async () => {
  const htmlWithSignIn =
    '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="style-src \'self\';" /><meta name="credit-os-mode" content="synthetic" /><meta name="credit-os-sign-in" content="off" /></head><body></body></html>';
  const fulfilled = await runSettingsRoute(htmlWithSignIn);

  assert.doesNotMatch(fulfilled.body, /content="synthetic"/u);
  assert.doesNotMatch(fulfilled.body, /content="off"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-mode"\s+content="live"/u);
  assert.match(fulfilled.body, /<meta\b[^>]*name="credit-os-sign-in"\s+content="on"/u);
});
