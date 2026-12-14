import assert from "node:assert/strict";
import { test } from "node:test";
import { firstPaintToggleState } from "./motion-proof-s2.mjs";

const defaultFirst = [{ id: 1, parent: undefined, values: { opacity: "1", transform: "none" } }];

function makeSample({
  changed = {},
  membership = [],
  styleMutations = 0,
  svgMutations = 0,
  animationCount = 0,
  first = defaultFirst,
} = {}) {
  return {
    first,
    animationCount,
    afterFirst: {
      changed,
      membership,
      styleMutations,
      svgMutations,
    },
  };
}

test("1. raw still with maxDetachPx 0 and still settled sample stays still", () => {
  const sample = makeSample();
  const settled = makeSample();
  assert.equal(
    firstPaintToggleState(sample, {
      fontStatusAtMount: "loaded",
      maxDetachPx: 0,
      settled,
    }),
    "still",
  );
  assert.equal(
    firstPaintToggleState(sample, {
      fontStatusAtMount: "loading",
      maxDetachPx: 0,
      settled,
    }),
    "still",
  );
});

test("2. Chrome/Edge font-swap trace with box-only changes at mount stays still", () => {
  const settled = makeSample();
  for (const changed of [
    { span: ["width", "rect"] },
    { span: ["rect"] },
    { span: ["height", "rect"] },
  ]) {
    const sample = makeSample({ changed });
    assert.equal(
      firstPaintToggleState(sample, {
        fontStatusAtMount: "loading",
        maxDetachPx: 0,
        settled,
      }),
      "still",
    );
  }
});

test("3. box-only width/rect change when fonts are already loaded counts as moved", () => {
  const sample = makeSample({ changed: { span: ["width", "rect"] } });
  const settled = makeSample();
  for (const fontStatusAtMount of ["loaded", "unloaded", undefined]) {
    assert.equal(
      firstPaintToggleState(sample, {
        fontStatusAtMount,
        maxDetachPx: 0,
        settled,
      }),
      "moved",
    );
  }
});

test("4. non-box property change while fonts are loading counts as moved", () => {
  const settled = makeSample();
  for (const prop of ["transform", "opacity", "left", "clipPath", "fill", "heat"]) {
    assert.equal(
      firstPaintToggleState(makeSample({ changed: { span: [prop] } }), {
        fontStatusAtMount: "loading",
        maxDetachPx: 0,
        settled,
      }),
      "moved",
      `${prop} alone must count as moved`,
    );
    assert.equal(
      firstPaintToggleState(makeSample({ changed: { span: ["width", "rect", prop] } }), {
        fontStatusAtMount: "loading",
        maxDetachPx: 0,
        settled,
      }),
      "moved",
      `${prop} alongside width/rect must count as moved`,
    );
  }
});

test("5. animations, style/SVG writes, or visible membership changes while loading count as moved", () => {
  const settled = makeSample();
  const base = { fontStatusAtMount: "loading", maxDetachPx: 0, settled };

  assert.equal(firstPaintToggleState(makeSample({ animationCount: 1 }), base), "moved");
  assert.equal(
    firstPaintToggleState(
      makeSample({ changed: { span: ["width", "rect"] }, animationCount: 1 }),
      base,
    ),
    "moved",
  );
  assert.equal(firstPaintToggleState(makeSample({ styleMutations: 1 }), base), "moved");
  assert.equal(
    firstPaintToggleState(makeSample({ changed: { span: ["rect"] }, styleMutations: 1 }), base),
    "moved",
  );
  assert.equal(firstPaintToggleState(makeSample({ svgMutations: 1 }), base), "moved");
  assert.equal(
    firstPaintToggleState(makeSample({ changed: { span: ["rect"] }, svgMutations: 1 }), base),
    "moved",
  );

  for (const change of ["added", "shown", "hidden", "removed"]) {
    assert.equal(
      firstPaintToggleState(
        makeSample({
          changed: { span: ["rect"] },
          membership: [{ id: 1, name: "span", change }],
        }),
        base,
      ),
      "moved",
      `visible membership ${change} must count as moved`,
    );
  }
});

test("6. marker detachment maxDetachPx > 1 counts as moved even while fonts are loading", () => {
  const settled = makeSample();
  assert.equal(
    firstPaintToggleState(makeSample({ changed: { span: ["width", "rect"] } }), {
      fontStatusAtMount: "loading",
      maxDetachPx: 1,
      settled,
    }),
    "still",
  );
  assert.equal(
    firstPaintToggleState(makeSample(), {
      fontStatusAtMount: "loading",
      maxDetachPx: 1.01,
      settled,
    }),
    "moved",
  );
  assert.equal(
    firstPaintToggleState(makeSample({ changed: { span: ["width", "rect"] } }), {
      fontStatusAtMount: "loading",
      maxDetachPx: 4,
      settled,
    }),
    "moved",
  );
});

test("7. post-fonts.ready settled sample moving counts as moved", () => {
  const sample = makeSample();
  assert.equal(
    firstPaintToggleState(sample, {
      fontStatusAtMount: "loading",
      maxDetachPx: 0,
      settled: makeSample({ changed: { span: ["rect"] } }),
    }),
    "moved",
  );
  assert.equal(
    firstPaintToggleState(sample, {
      fontStatusAtMount: "loading",
      maxDetachPx: 0,
      settled: makeSample({ animationCount: 1 }),
    }),
    "moved",
  );
  assert.equal(
    firstPaintToggleState(sample, {
      fontStatusAtMount: "loading",
      maxDetachPx: 0,
      settled: makeSample({ styleMutations: 1 }),
    }),
    "moved",
  );
});
