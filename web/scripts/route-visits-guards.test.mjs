import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { checkRoutes, visitsFor } from "./route-visits.mjs";

function withTempRoot(prefix, body) {
  const root = mkdtempSync(path.join(tmpdir(), prefix));
  try {
    body(root);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

test("a parameterised route with no fixture params is reported as a failure", () => {
  withTempRoot("credit-os-visits-guard-", (root) => {
    mkdirSync(path.join(root, "pages", "signal"), { recursive: true });
    mkdirSync(path.join(root, "fixtures"));
    writeFileSync(
      path.join(root, "pages", "signal", "routes.tsx"),
      'export const routes = [{ path: "/signal/:tab" }];',
    );
    writeFileSync(path.join(root, "fixtures", "signal.json"), JSON.stringify({ params: {} }));
    const { visits, failures } = visitsFor(
      "signal",
      path.join(root, "pages"),
      path.join(root, "fixtures"),
    );
    assert.deepEqual(visits, []);
    assert.deepEqual(failures, [
      "/signal/:tab is parameterised and fixtures/signal.json has no params for it",
    ]);
  });
});

test("the route checker fails when the unknown hash does not draw Page not found", () => {
  withTempRoot("credit-os-route-guard-", (root) => {
    const folder = path.join(root, "built");
    mkdirSync(folder);
    writeFileSync(path.join(folder, "index.html"), "<!doctype html>");
    const original = console.log;
    const lines = [];
    console.log = (...parts) => lines.push(parts.join(" "));
    let result;
    try {
      result = checkRoutes({
        browser: "test",
        folder,
        work: path.join(root, "work"),
        dumpPage: () => ({ dom: "<main><h1>Route</h1></main>", log: "" }),
        problems: () => [],
      });
    } finally {
      console.log = original;
    }
    assert.equal(result, false);
    assert.ok(lines.some((line) => line.startsWith("FAIL route visits: an unknown hash expects")));
  });
});
