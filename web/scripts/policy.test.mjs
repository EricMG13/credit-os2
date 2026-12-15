// The content security policy of the built page, pinned exactly so a dropped directive fails the gates.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

const POLICY =
  "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'";

test("built dist/index.html carries exactly the pinned content security policy", () => {
  const html = readFileSync(path.join(import.meta.dirname, "..", "dist", "index.html"), "utf8");
  const metas = [...html.matchAll(/<meta\b[^>]*http-equiv="Content-Security-Policy"[^>]*>/g)];
  assert.equal(metas.length, 1);
  const content = /\bcontent="([^"]*)"/.exec(metas[0][0])?.[1];
  assert.equal(content, POLICY);
});

test("built dist/connected.html keeps offline connections disabled", () => {
  const html = readFileSync(path.join(import.meta.dirname, "..", "dist", "connected.html"), "utf8");
  assert.match(html, /http-equiv="Content-Security-Policy"[^>]+connect-src 'none'(?:;|")/);
});

test("built dist/front.html carries its own pinned policy: connections to the page's own address only", () => {
  const html = readFileSync(path.join(import.meta.dirname, "..", "dist", "front.html"), "utf8");
  const metas = [...html.matchAll(/<meta\b[^>]*http-equiv="Content-Security-Policy"[^>]*>/g)];
  assert.equal(metas.length, 1);
  const content = /\bcontent="([^"]*)"/.exec(metas[0][0])?.[1];
  assert.equal(content, POLICY.replace("connect-src 'none'", "connect-src 'self'"));
});
