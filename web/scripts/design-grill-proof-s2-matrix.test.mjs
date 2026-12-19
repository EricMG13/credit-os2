import assert from "node:assert/strict";
import test from "node:test";

import { CASES } from "./design-grill-proof-s2.mjs";

// Spec docs/superpowers/specs/2026-12-16-design-grill-fixes.md section 9: every slice proof
// runs across 1024, 1280 and 1440 px and Light, Dim and Dark.
test("S2 proof covers the full 3x3 theme by width matrix", () => {
  const expected = ["light", "dim", "dark"].flatMap((theme) =>
    [1024, 1280, 1440].map((width) => `${theme}@${width}`),
  );
  const actual = (CASES ?? []).map(([theme, width]) => `${theme}@${width}`);
  assert.equal(new Set(actual).size, actual.length, "no duplicate cases");
  assert.deepEqual([...actual].sort(), [...expected].sort());
});
