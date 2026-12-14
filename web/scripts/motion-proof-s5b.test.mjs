import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { settledWithinEnvelope, textFragmentHref } from "./motion-proof-s5b.mjs";

test("textFragmentHref builds a # text-fragment href with every hyphen percent-encoded", () => {
  const ratings = textFragmentHref("#", "2026-03-31 · Median B-");
  assert.equal(ratings, "#:~:text=2026%2D03%2D31%20%C2%B7%20Median%20B%2D");
  assert.equal(ratings.startsWith("#"), true);
  assert.equal(ratings.includes("-"), false);

  const ols = textFragmentHref("", "Slope -1/5 · Intercept 4/5");
  assert.equal(ols, "#:~:text=Slope%20%2D1%2F5%20%C2%B7%20Intercept%204%2F5");
  assert.equal(ols.startsWith("#"), true);
  assert.equal(ols.includes("-"), false);

  assert.equal(textFragmentHref("#modules:~:text=prior", "a-b"), "#modules:~:text=a%2Db");
});

test("settledWithinEnvelope accepts settling within 3 median frame gaps and rejects too fast or slow", () => {
  assert.equal(settledWithinEnvelope(166.6, 200, 16.7), true);
  assert.equal(settledWithinEnvelope(100, 200, 16.7), false);
  assert.equal(settledWithinEnvelope(320, 200, 16.7), false);
});

test("motion-proof-s5b selects the X axis via combobox role rather than getByLabel", () => {
  const source = readFileSync(new URL("./motion-proof-s5b.mjs", import.meta.url), "utf8");
  assert.equal(source.includes('getByRole("combobox", { name: "X axis", exact: true })'), true);
  assert.equal(source.includes('getByLabel("X axis"'), false);
});
