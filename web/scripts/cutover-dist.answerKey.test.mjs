import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

const dist = path.resolve(import.meta.dirname, "../dist");

test("dist contains no removed auth routes", () => {
  for (const name of ["index.html", "connected.html", "front.html"])
    assert.ok(existsSync(path.join(dist, name)), `${name} is missing. Build web/dist first.`);

  const removedRoute = /\/auth\/(start|callback|passcode)/u;
  const violations = [];
  for (const entry of readdirSync(dist, { recursive: true, withFileTypes: true })) {
    if (!entry.isFile()) continue;
    const file = path.join(entry.parentPath, entry.name);
    if (removedRoute.test(readFileSync(file, "utf8"))) violations.push(path.relative(dist, file));
  }
  assert.deepEqual(violations.sort(), []);
});
