import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { readConnectedAsset } from "./connected-static.mjs";

test("the connected fixture returns HTTP 400 for an undecodable path", () => {
  assert.equal(readConnectedAsset(tmpdir(), "/%").status, 400);
});

test("the connected fixture serves an asset and returns HTTP 404 for a directory", (t) => {
  const root = mkdtempSync(path.join(tmpdir(), "credit-os-assets-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  mkdirSync(path.join(root, "assets"));
  writeFileSync(path.join(root, "assets", "credit os.js"), "export {}");
  assert.equal(readConnectedAsset(root, "/assets/credit%20os.js").body?.toString(), "export {}");
  assert.equal(readConnectedAsset(root, "/assets/").status, 404);
});

test("the connected fixture serves links within dist and declines links outside it", (t) => {
  const work = mkdtempSync(path.join(tmpdir(), "credit-os-confinement-"));
  t.after(() => rmSync(work, { recursive: true, force: true }));
  const root = path.join(work, "dist");
  const outside = path.join(work, "outside");
  mkdirSync(root);
  mkdirSync(outside);
  mkdirSync(path.join(root, "assets"));
  writeFileSync(path.join(root, "assets", "inside.js"), "export {}");
  writeFileSync(path.join(outside, "outside.js"), "export {}");
  symlinkSync(path.join(root, "assets"), path.join(root, "internal"), "junction");
  symlinkSync(outside, path.join(root, "external"), "junction");
  assert.equal(readConnectedAsset(root, "/internal/inside.js").status, 200);
  assert.equal(readConnectedAsset(root, "/external/outside.js").status, 404);
});
