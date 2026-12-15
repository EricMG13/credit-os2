// Plain-source checks of the two programs (the picture itself is proved in the browser).
import { describe, expect, it } from "vitest";
import { DOT_VERTEX, SYMBOL_FRAGMENT } from "./programs";

describe("no undefined arithmetic", () => {
  it("has no pow with a base that can be below zero: squares are products, the one pow is guarded", () => {
    const sources = DOT_VERTEX + SYMBOL_FRAGMENT;
    expect(sources.match(/\bpow\s*\(/gu)).toHaveLength(1);
    expect(sources).toContain("pow(max(fil, 0.), 2.2)");
  });

  it("sends a dot with no light out of the clip volume with a point size of 1, never writing 0", () => {
    expect(DOT_VERTEX).toMatch(
      /if\s*\(\s*L\s*<\s*\.004\s*\)\s*\{[^}]*gl_Position\s*=\s*vec4\(2\.[^}]*gl_PointSize\s*=\s*1\.\s*;/u,
    );
    expect(DOT_VERTEX).not.toMatch(/gl_PointSize\s*=[^;]*step\s*\(/u);
  });
});
