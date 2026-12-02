import { readdirSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("coverageBento folder", () => {
  it("has no two files whose names differ only by case", () => {
    const stems = readdirSync(import.meta.dirname).map((name) =>
      name.replace(/\.[^.]+$/, "").toLowerCase(),
    );
    const dupes = stems.filter((s, i) => stems.indexOf(s) !== i);
    expect(dupes).toEqual([]);
  });
});
