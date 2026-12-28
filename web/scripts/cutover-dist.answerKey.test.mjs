import assert from "node:assert/strict";
import { existsSync, opendirSync, readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";

const dist = path.resolve(import.meta.dirname, "../dist");

test("dist contains no removed auth routes", () => {
  for (const name of ["index.html", "connected.html", "front.html"])
    assert.ok(existsSync(path.join(dist, name)), `${name} is missing. Build web/dist first.`);

  const removedRoute = /\/auth\/(start|callback|passcode)/u;
  const violations = [];
  const folders = [dist];
  let count = 0;
  for (const folder of folders) {
    const entries = opendirSync(folder);
    try {
      for (let entry = entries.readSync(); entry !== null; entry = entries.readSync()) {
        count += 1;
        assert.ok(count <= 1000, "The dist scan exceeded 1000 entries.");
        const file = path.join(folder, entry.name);
        if (entry.isDirectory()) folders.push(file);
        if (entry.isFile() && removedRoute.test(readFileSync(file, "utf8"))) {
          violations.push(path.relative(dist, file));
        }
      }
    } finally {
      entries.closeSync();
    }
  }
  assert.deepEqual(violations.sort(), []);
});
