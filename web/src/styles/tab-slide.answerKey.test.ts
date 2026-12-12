import { readFileSync } from "node:fs";
import path from "node:path";

const css = readFileSync(path.join(import.meta.dirname, "clean-sheet-report.css"), "utf8").replace(
  /\r\n/g,
  "\n",
);
const norm = (s: string) => s.replace(/\s+/g, " ").trim();

/** Brace-balanced bodies of every block opened by `opener`, with the [start, end) span in `src`
 * and whether it sits inside an `@layer` block. */
function blocks(src: string, opener: string) {
  const out: { body: string; start: number; end: number; inLayer: boolean }[] = [];
  let from = 0;
  for (let at = src.indexOf(opener, from); at >= 0; at = src.indexOf(opener, from)) {
    let depth = 1;
    let i = at + opener.length;
    while (depth > 0 && i < src.length) {
      if (src[i] === "{") depth++;
      else if (src[i] === "}") depth--;
      i++;
    }
    out.push({
      body: src.slice(at + opener.length, i - 1),
      start: at,
      end: i,
      inLayer: layerSpans(src).some(([s, e]) => at > s && at < e),
    });
    from = i;
  }
  return out;
}

function layerSpans(src: string): [number, number][] {
  const spans: [number, number][] = [];
  for (const m of src.matchAll(/@layer[^;{]*\{/g)) {
    const at = m.index;
    let depth = 1;
    let i = at + m[0].length;
    while (depth > 0 && i < src.length) {
      if (src[i] === "{") depth++;
      else if (src[i] === "}") depth--;
      i++;
    }
    spans.push([at, i]);
  }
  return spans;
}

const SUPPORTS = "@supports (anchor-name: --a) {";
const MOTION = "@media (prefers-reduced-motion: no-preference) {";

const supports = blocks(css, SUPPORTS).filter((b) => !b.inLayer);
const motion = blocks(css, MOTION);
const supportsText = norm(supports.map((b) => b.body).join("\n"));
const motionText = norm(motion.map((b) => b.body).join("\n"));

/** The css with each given block removed (descending order keeps spans valid). */
function without(src: string, bs: { start: number; end: number }[]) {
  return [...bs]
    .sort((a, b) => b.start - a.start)
    .reduce((acc, b) => acc.slice(0, b.start) + acc.slice(b.end), src);
}

/** The declaration text of the first rule whose selector is exactly `selector`. */
function rule(text: string, selector: string): string {
  const m = new RegExp(
    `(?:^|[}\\s])${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} \\{([^}]*)\\}`,
  ).exec(text);
  return m?.[1] ? norm(m[1]) : "";
}

describe("report tab sliding underline", () => {
  it("has an unlayered @supports (anchor-name) block", () => {
    expect(supports.length).toBeGreaterThan(0);
  });

  it("anchors the current tab and draws the underline from it", () => {
    expect(rule(supportsText, ".report-nav")).toContain("position: relative");
    const current = rule(supportsText, '.report-nav > a[aria-current="page"]');
    expect(current).toContain("anchor-name: --report-tab");
    expect(current).toContain("border-bottom-color: transparent");
    const after = rule(supportsText, ".report-nav::after");
    for (const d of [
      "position-anchor: --report-tab",
      "left: anchor(left)",
      "right: anchor(right)",
      "bottom: anchor(bottom)",
      "height: 2px",
      "background: var(--color-pastel-blue-ink)",
    ]) {
      expect(after).toContain(d);
    }
    expect(rule(supportsText, '.report-nav:not(:has(> a[aria-current="page"]))::after')).toContain(
      "display: none",
    );
  });

  it("transitions the underline only under no-preference, at most 200ms, ruled easing", () => {
    const after = rule(motionText, ".report-nav::after");
    expect(after).toContain("transition-property: left, right, bottom");
    expect(after).toContain("transition-duration: 200ms");
    expect(after).toContain("transition-timing-function: cubic-bezier(0.2, 0, 0, 1)");
    for (const m of after.matchAll(/(?:transition|animation)[^;]*?(\d+(?:\.\d+)?)(ms|s)\b/g)) {
      const ms = m[2] === "s" ? Number(m[1]) * 1000 : Number(m[1]);
      expect(ms).toBeLessThanOrEqual(200);
    }
  });

  it("has no .report-nav transition outside no-preference blocks", () => {
    const outside = without(css, motion);
    for (const m of outside.matchAll(/([^{}]*)\{([^{}]*)\}/g)) {
      if ((m[1] ?? "").includes(".report-nav")) expect(m[2] ?? "").not.toContain("transition");
    }
  });
});
