// S6-B0 K5: small text on Coverage reads text-small-strong (plan §6 K5, §5.7; the lead widened the scan).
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
const STRONG = /text-small-strong|var\(--color-text-small-strong\)/u;

/** Every non-test source of Coverage's page, panels and bento cards, as `path` relative to `connected/`. */
function sources(): { file: string; lines: string[] }[] {
  const list = ["Coverage.tsx"];
  for (const dir of ["coverage", "coverageBento"]) {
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

/** Each offending site as `file:line`, with the reason. */
function offences(): string[] {
  const found: string[] = [];
  for (const { file, lines } of sources()) {
    lines.forEach((line, at) => {
      const site = `${file}:${String(at + 1)}`;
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

  it("(a) the first four resolve to text-small-strong", () => {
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
