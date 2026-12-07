import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { STATED_GAP_CELL, statedGapReason } from "./statedGap";

// The cases are shared with tests/test_stated_gap_fixture.py, which checks the Python pattern.
const ROOT = path.resolve(import.meta.dirname, "../../../..");
const CASES = (
  JSON.parse(fs.readFileSync(path.join(ROOT, "tests/fixtures/stated-gap/cases.json"), "utf8")) as {
    cases: { text: string; gap: boolean; reason: string | null }[];
  }
).cases;

describe("STATED_GAP_CELL", () => {
  it.each(CASES)("reads $text as gap=$gap", ({ text, gap, reason }) => {
    expect(STATED_GAP_CELL.test(text)).toBe(gap);
    expect(statedGapReason(text)).toBe(reason);
  });
});
