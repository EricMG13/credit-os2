import { readFileSync } from "node:fs";
import path from "node:path";

const css = readFileSync(path.join(import.meta.dirname, "clean-sheet-report.css"), "utf8").replace(
  /\r\n/g,
  "\n",
);
const norm = (s: string) => s.replace(/\s+/g, " ").trim();

/** Brace-balanced bodies of every block opened by `opener`, with a flag for sitting inside `@layer`. */
function blocks(src: string, opener: string) {
  const layers: [number, number][] = [];
  for (const m of src.matchAll(/@layer[^;{]*\{/g)) {
    let depth = 1;
    let i = m.index + m[0].length;
    while (depth > 0 && i < src.length) {
      if (src[i] === "{") depth++;
      else if (src[i] === "}") depth--;
      i++;
    }
    layers.push([m.index, i]);
  }
  const out: { body: string; inLayer: boolean }[] = [];
  for (let at = src.indexOf(opener); at >= 0;) {
    let depth = 1;
    let i = at + opener.length;
    while (depth > 0 && i < src.length) {
      if (src[i] === "{") depth++;
      else if (src[i] === "}") depth--;
      i++;
    }
    out.push({
      body: src.slice(at + opener.length, i - 1),
      inLayer: layers.some(([s, e]) => at > s && at < e),
    });
    at = src.indexOf(opener, i);
  }
  return out;
}

const supports = blocks(css, "@supports (anchor-name: --a) {").filter((b) => !b.inLayer);
const forced = supports.flatMap((b) => blocks(b.body, "@media (forced-colors: active) {"));

describe("report tab underline survives forced colours and print", () => {
  it("keeps the underline in forced-colors mode", () => {
    const text = norm(forced.map((b) => b.body).join("\n"));
    const m = /\.report-nav::after \{([^}]*)\}/.exec(text);
    const decl = m?.[1] ? norm(m[1]) : "";
    expect(decl).toContain("background: CanvasText");
    expect(decl).toContain("forced-color-adjust: none");
  });

  it("prints the underline with background graphics off", () => {
    const text = norm(supports.map((b) => b.body).join("\n"));
    const m = /\.report-nav::after \{([^}]*)\}/.exec(text);
    expect(m?.[1] ? norm(m[1]) : "").toContain("print-color-adjust: exact");
  });
});
