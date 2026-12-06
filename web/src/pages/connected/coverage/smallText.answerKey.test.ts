// S6-B0 K5: small text on Coverage reads text-text-small-strong (plan §6 K5, §5.7; the lead widened the scan).
// Only `text-text-small-strong` or `var(--color-text-small-strong)` count: the bare utility
// `text-small-strong` is not a class the build generates (theme.css:359 lists text-text-small-strong).
// Selectors and sources: styles/clean-sheet-coverage.css (the rules() reader is copied from
// coverage/coverageCss.test.ts:11-20); `--color-text-small-strong` is defined at styles/theme.css:19.
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";

const here = path.join(import.meta.dirname, ".."); // web/src/pages/connected
const css = readFileSync(path.join(here, "../../styles/clean-sheet-coverage.css"), "utf8");

/** The declarations of every rule whose selector list contains `selector`, joined. */
function rules(selector: string): string {
  const found: string[] = [];
  const bare = css.replace(/\/\*[\s\S]*?\*\//gu, "");
  for (const match of bare.matchAll(/([^{}]+)\{([^{}]*)\}/gu)) {
    const list = (match[1] ?? "").split(",").map((item) => item.trim().replace(/\s+/gu, " "));
    if (list.includes(selector)) found.push(match[2] ?? "");
  }
  return found.join(";");
}

const SIX = [
  ".cs-cov-asof",
  ".cs-cov-field",
  ".cs-cov-table thead th",
  ".cs-cov-position",
  ".cs-cov-tick",
  ".cs-cov-axis",
];
const FORBIDDEN_IN_CSS =
  /text-text-secondary|text-text-tertiary|--cs-ink-secondary|--color-text-secondary|--color-text-tertiary/u;
const STRONG = /text-text-small-strong|var\(--color-text-small-strong\)/u;
// a whole class token `text-small-strong` (not the tail of `text-text-small-strong`)
const BARE_STRONG = /(?<![\w-])text-small-strong(?![\w-])/u;

/** Every non-test source of Coverage's page, panels and bento cards, as `path` relative to `connected/`. */
function sources(): { file: string; lines: string[] }[] {
  const list = ["Coverage.tsx"];
  for (const dir of ["coverage", "coverageBento", "workbench"]) {
    for (const name of readdirSync(path.join(here, dir)).sort()) {
      if (name.endsWith(".tsx") && !name.endsWith(".test.tsx")) list.push(`${dir}/${name}`);
    }
  }
  return list.map((file) => ({
    file,
    lines: readFileSync(path.join(here, file), "utf8").split("\n"),
  }));
}

const SMALL_CLASS = /\btext-(?:caption|small|xs|sm|\[1[234](?:\.\d+)?px\])(?![\w-])/u;
const WEAK_CLASS = /\btext-text-(?:secondary|tertiary)\b/u;
const ALWAYS_WEAK =
  /fill-text-secondary|fill-text-tertiary|var\(--cs-ink-secondary\)|var\(--color-text-secondary\)|var\(--color-text-tertiary\)/u;
// fontSize 12-14 as a JSX number, a quoted px string, or a style/CSS value
const SMALL_FONT = /fontSize[=:]\s*\{?\s*["']?(?:1[234])(?:\.\d+)?(?:px)?["']?/u;

/**
 * Composed-constants heuristic (per file): collect top-level `const NAME = "..."` strings. For each
 * `cx(...)` call or `className={...}` expression, take the identifiers in it; if one constant among
 * them holds a 12-14 px size class and a constant among them holds a weak colour class, flag the
 * call's line. (The size and colour may sit in different constants, as StripPopover's BUTTON and OFF did.)
 */
function composed(file: string, lines: string[]): string[] {
  const text = lines.join("\n");
  const consts = new Map<string, string>();
  for (const m of text.matchAll(
    /^const\s+(\w+)\s*(?::[^=\n]+)?=\s*(["'])((?:(?!\2)[^\\\n]|\\.)*)\2/gmu,
  )) {
    consts.set(m[1] ?? "", m[3] ?? "");
  }
  const found: string[] = [];
  for (const start of text.matchAll(/\bcx\(|className=\{/gu)) {
    const open = start.index + start[0].length;
    let depth = 1;
    let at = open;
    for (; at < text.length && depth > 0; at += 1) {
      const ch = text[at];
      if (ch === "(" || ch === "{") depth += 1;
      else if (ch === ")" || ch === "}") depth -= 1;
    }
    const names = [...text.slice(open, at).matchAll(/\b[A-Za-z_]\w*\b/gu)].map((n) => n[0]);
    const bodies = names.filter((n) => consts.has(n)).map((n) => consts.get(n) ?? "");
    if (bodies.some((b) => SMALL_CLASS.test(b)) && bodies.some((b) => WEAK_CLASS.test(b))) {
      const line = text.slice(0, start.index).split("\n").length;
      found.push(
        `${file}:${String(line)} composes a small-size constant with a weak-colour constant`,
      );
    }
  }
  return found;
}

/** Each offending site as `file:line`, with the reason. */
function offences(): string[] {
  const found: string[] = [];
  for (const { file, lines } of sources()) {
    found.push(...new Set(composed(file, lines)));
    lines.forEach((line, at) => {
      const site = `${file}:${String(at + 1)}`;
      if (BARE_STRONG.test(line)) {
        found.push(
          `${site} uses the bare class text-small-strong; the class is text-text-small-strong`,
        );
      }
      if (ALWAYS_WEAK.test(line)) found.push(`${site} uses a weak text colour for fill or style`);
      // one string literal holding both a small size and a weak colour
      for (const literal of line.matchAll(/(["'`])((?:(?!\1)[^\\\n]|\\.)*)\1/gu)) {
        const body = literal[2] ?? "";
        if (SMALL_CLASS.test(body) && WEAK_CLASS.test(body)) {
          found.push(`${site} pairs a small size with text-text-secondary or -tertiary`);
        }
      }
      if (SMALL_FONT.test(line) && WEAK_CLASS.test(line)) {
        found.push(`${site} sets fontSize 12-14 beside text-text-secondary or -tertiary`);
      }
    });
  }
  return found;
}

describe("small text answer key", () => {
  it("(a) the six selectors have a rule and none uses a weak text colour", () => {
    for (const selector of SIX) {
      const body = rules(selector);
      expect(body, `${selector} has a rule`).not.toBe("");
      expect(body, selector).not.toMatch(FORBIDDEN_IN_CSS);
    }
  });

  it("(a) the first four resolve to text-text-small-strong", () => {
    for (const selector of SIX.slice(0, 4)) expect(rules(selector), selector).toMatch(STRONG);
  });

  it("(a) the two SVG selectors fill with small-strong at 12 px or more", () => {
    for (const selector of [".cs-cov-tick", ".cs-cov-axis"]) {
      const body = rules(selector);
      expect(body, selector).toMatch(/fill:\s*var\(--color-text-small-strong\)/u);
      const size = /font-size:\s*(\d+(?:\.\d+)?)px/u.exec(body);
      expect(size, `${selector} has a px font-size`).not.toBeNull();
      expect(Number(size?.[1]), selector).toBeGreaterThanOrEqual(12);
    }
  });

  it("(b) the three G-24 selectors have no rule", () => {
    for (const selector of [".cs-cov-rail-group legend", ".cs-cov-range span", ".cs-cov-legend"]) {
      expect(rules(selector), selector).toBe("");
    }
  });

  it("(c) no TSX site pairs a small size with a weak text colour, or fills or styles with one", () => {
    expect(offences()).toEqual([]);
  });
});
