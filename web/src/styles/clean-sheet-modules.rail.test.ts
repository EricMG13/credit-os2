import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const here = import.meta.dirname;
const css = readFileSync(path.join(here, "clean-sheet-modules.css"), "utf8");

function stripLayerComponents(source: string): string {
  const start = source.indexOf("@layer components");
  if (start < 0) return source;
  const open = source.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === "{") depth += 1;
    else if (source[i] === "}") {
      depth -= 1;
      if (depth === 0) return source.slice(0, start) + source.slice(i + 1);
    }
  }
  return source;
}

describe("clean-sheet-modules.css sticky rail & CP-4 slot spacing", () => {
  it("defines the desktop sticky .cs-mod-rail height/scroll outside @layer components so utility classes cannot clip Stage 05", () => {
    const unlayered = stripLayerComponents(css);
    expect(unlayered).toMatch(/@media\s*\(min-width:\s*1024px\)/);
    expect(unlayered).toMatch(/\.cs-mod-rail/);
    expect(unlayered).toMatch(/position:\s*sticky/);
    expect(unlayered).toMatch(/top:\s*calc\(var\(--cs-topbar-h\)\s*\+\s*var\(--cs-pad-card\)\)/);
    expect(unlayered).toMatch(
      /max-height:\s*calc\(100vh\s*-\s*(?:var\(--cs-topbar-h\)\s*-\s*var\(--cs-pad-card\)\s*\*\s*2|5rem)\)/,
    );
    expect(unlayered).toMatch(/overflow-y:\s*auto/);
  });

  it("gives #module-slot-baskets and #module-slot-structure pb-3 bottom padding", () => {
    expect(css).toMatch(/#module-slot-baskets[\s\S]*#module-slot-structure/);
    expect(css).toMatch(
      /pb-3|padding-bottom:\s*(?:0\.75rem|12px|calc\(3\s*\*\s*var\(--cs-grid\)\))/,
    );
  });
});
