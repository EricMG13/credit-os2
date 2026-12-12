import { readFileSync } from "node:fs";
import path from "node:path";

const read = (rel: string) =>
  readFileSync(path.join(import.meta.dirname, "..", rel), "utf8").replace(/\r\n/g, "\n");
const pipeline = read("components/pipeline/pipeline.css");
const activity = read("pages/run/activity/activity.css");

/** The text of every `@media (prefers-reduced-motion: no-preference)` block (brace-balanced). */
function blocks(css: string): string[] {
  const out: string[] = [];
  const re = /@media \(prefers-reduced-motion: no-preference\) \{/g;
  for (let m = re.exec(css); m; m = re.exec(css)) {
    let depth = 1;
    let i = re.lastIndex;
    while (depth > 0 && i < css.length) {
      if (css[i] === "{") depth++;
      else if (css[i] === "}") depth--;
      i++;
    }
    out.push(css.slice(re.lastIndex, i - 1));
  }
  return out;
}

const motionBlocks = (css: string): string => blocks(css).join("\n");

const outside = (css: string) => blocks(css).reduce((s, b) => s.replace(b, ""), css);

describe("one-off motion lives inside no-preference", () => {
  it.each([
    ["@keyframes feed-entry-in", activity],
    [".feed-entry-new", activity],
    [".run-step-marker {", activity],
    [".pipeline-node", pipeline],
  ])("%s occurs only inside the block", (needle, css) => {
    expect(motionBlocks(css)).toContain(needle);
    expect(outside(css)).not.toContain(needle);
  });

  it("keeps every new duration at or under 200ms and uses the ruled easing", () => {
    for (const block of [motionBlocks(activity), motionBlocks(pipeline)]) {
      for (const decl of block.matchAll(/(?:animation|transition)(?:-duration)?\s*:([^;]*)/g)) {
        // the pre-existing 1.2s dash loop is live run state, not a new one-off
        const value = decl[1] ?? "";
        if (value.includes("pipeline-flow-y")) continue;
        for (const d of value.matchAll(/(\d+(?:\.\d+)?)(ms|s)\b/g)) {
          const n = Number(d[1] ?? "0");
          const ms = d[2] === "s" ? n * 1000 : n;
          expect(ms).toBeLessThanOrEqual(200);
        }
      }
    }
    expect(motionBlocks(activity)).toMatch(/\.feed-entry-new[^}]*cubic-bezier\(0\.2, 0, 0, 1\)/);
    expect(motionBlocks(activity)).toMatch(
      /\.run-step-marker \{[^}]*cubic-bezier\(0\.2, 0, 0, 1\)/,
    );
    expect(motionBlocks(pipeline)).toMatch(/\.pipeline-node \{[^}]*cubic-bezier\(0\.2, 0, 0, 1\)/);
  });

  it("scopes the zero-duration hover override to link nodes", () => {
    const m = motionBlocks(pipeline);
    expect(m).toContain("a.pipeline-node:hover");
    expect(m).not.toMatch(/(^|\s)\.pipeline-node:hover/);
  });

  it("outside() strips every no-preference block, not just the first", () => {
    const css =
      "@media (prefers-reduced-motion: no-preference) {\n.a { x: 1; }\n}\n.keep { y: 2; }\n" +
      "@media (prefers-reduced-motion: no-preference) {\n.second-only { z: 3; }\n}\n";
    expect(outside(css)).not.toContain(".second-only");
    expect(outside(css)).not.toContain(".a {");
    expect(outside(css)).toContain(".keep");
  });
});
