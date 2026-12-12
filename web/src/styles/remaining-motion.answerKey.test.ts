import { readFileSync } from "node:fs";
import path from "node:path";

const read = (relative: string) => readFileSync(path.join(import.meta.dirname, relative), "utf8");
const norm = (value: string) => value.replace(/\s+/g, " ").trim();
const MOTION = /@media\s*\(\s*prefers-reduced-motion\s*:\s*no-preference\s*\)\s*\{/g;
const LAYER = /@layer\b[^;{}]*\{/g;
const EASING = /cubic-bezier\(\s*0?\.2\s*,\s*0\s*,\s*0\s*,\s*1\s*\)/;

/** Brace-balanced block bodies and their spans in the original stylesheet. */
function blocks(css: string, opener: RegExp) {
  const openings = new RegExp(opener);
  const found: { start: number; end: number; body: string }[] = [];
  for (let match = openings.exec(css); match; match = openings.exec(css)) {
    const start = match.index;
    const bodyStart = start + match[0].length;
    let depth = 1;
    let end = bodyStart;
    while (depth > 0 && end < css.length) {
      if (css[end] === "{") depth++;
      else if (css[end] === "}") depth--;
      end++;
    }
    found.push({ start, end, body: css.slice(bodyStart, end - 1) });
    openings.lastIndex = end;
  }
  return found;
}

function without(css: string, removed: ReturnType<typeof blocks>) {
  return [...removed]
    .reverse()
    .reduce((rest, { start, end }) => rest.slice(0, start) + rest.slice(end), css);
}

// The relevant selectors and values use comma lists with function arguments such as cubic-bezier.
const list = (value: string) => value.split(/,(?![^(]*\))/).map(norm);

function rules(css: string) {
  return [...css.matchAll(/([^{};]+)\{([^{}]*)\}/g)].map(([, selector = "", body = ""]) => {
    const entries = [...body.matchAll(/(?:^|;)\s*([\w-]+)\s*:\s*([^;]+)/g)].map(
      ([, name = "", value = ""]): [string, string] => [name, norm(value)],
    );
    return {
      selectors: list(selector),
      declarations: new Map(entries),
      motion: entries.filter(([name]) => /^(?:transition|animation)(?:-|$)/.test(name)),
    };
  });
}

function sheet(relative: string) {
  const css = read(relative).replace(/\/\*[\s\S]*?\*\//g, "");
  const motion = blocks(css, MOTION);
  return {
    all: rules(css),
    motion: motion.flatMap(({ body }) => rules(body)),
    outside: rules(without(css, motion)),
    unlayered: rules(without(css, blocks(css, LAYER))),
  };
}

type Rule = ReturnType<typeof rules>[number];

function ruleFor(rules: Rule[], selector: string) {
  const rule = rules.find((candidate) => candidate.selectors.includes(selector));
  assert(rule, `Expected ${selector} inside no-preference`);
  return rule.declarations;
}

function times(value: string) {
  return [...value.matchAll(/(?<![\w.-])([+-]?(?:\d*\.\d+|\d+))(ms|s)\b/g)].map(
    ([, amount, unit]) => Number(amount) * (unit === "s" ? 1000 : 1),
  );
}

function assertDurationCap(rules: Rule[]) {
  for (const { selectors, motion } of rules) {
    for (const [name, value] of motion) {
      for (const duration of times(value)) {
        expect(duration, `${selectors.join(", ")} — ${name}`).toBeLessThanOrEqual(200);
      }
    }
  }
}

function assertNoMotion(rules: Rule[], kind: "animation" | "transition") {
  for (const { selectors, motion } of rules) {
    const declarations = motion.filter(
      ([name, value]) => name.startsWith(kind) && value !== "none",
    );
    expect(declarations, `Unexpected ${kind} on ${selectors.join(", ")}`).toHaveLength(0);
  }
}

function valueAt(
  declarations: Map<string, string>,
  name: string,
  index: number,
  shorthand: string[],
) {
  const value = declarations.get(name);
  if (value === undefined) return shorthand[index] ?? "";
  const values = list(value);
  return values[index % values.length] ?? "";
}

function assertTransition(declarations: Map<string, string>, property: string) {
  const shorthand = list(declarations.get("transition") ?? "");
  const properties = declarations.get("transition-property");
  const index =
    properties === undefined
      ? shorthand.findIndex((item) => item.split(" ").includes(property))
      : list(properties).indexOf(property);
  expect(index, `Expected a transition of ${property}`).toBeGreaterThanOrEqual(0);

  const duration = valueAt(declarations, "transition-duration", index, shorthand);
  const curve = valueAt(declarations, "transition-timing-function", index, shorthand);
  expect(times(duration)[0], `${property} transition duration in milliseconds`).toBe(200);
  expect(curve, `${property} transition easing`).toMatch(EASING);
}

const indexCss = sheet("../index.css");
const shellCss = sheet("clean-sheet.css");
const figureCss = sheet("../components/chart/RevealFigure.module.css");
const reportCss = sheet("clean-sheet-report.css");
const details = (rule: Rule) => rule.selectors.some((s) => s.endsWith("::details-content"));
const targets = (selector: RegExp) => (rule: Rule) => rule.selectors.some((s) => selector.test(s));
const overlay = targets(/\.cs-rail-content(?![\w-])[^\s>+~]*$/);
const rail = targets(/\.cs-rail(?![\w-])[^\s>+~]*$/);
const traceItem = targets(/\[data-trace-item\]/);

describe("remaining one-off motion", () => {
  it("eases the native details content inside no-preference", () => {
    const rule = ruleFor(indexCss.motion, "details::details-content");
    expect(rule.get("interpolate-size")).toBe("allow-keywords");
    expect(rule.get("transition-behavior")).toBe("allow-discrete");
    expect(rule.get("overflow-clip-margin")).toBeDefined();
    assertTransition(rule, "block-size");
    assertTransition(rule, "content-visibility");
    assertDurationCap(indexCss.motion.filter(details));
  });

  it("eases the shell rail overlay's inline size inside no-preference", () => {
    assertTransition(ruleFor(shellCss.motion, ".cs-rail-content"), "inline-size");
    assertDurationCap(shellCss.motion.filter(overlay));
  });

  it("draws the chart figure inside no-preference within 200ms using the ruled easing", () => {
    const animated = figureCss.motion.filter(
      ({ declarations }) => declarations.has("animation") || declarations.has("animation-name"),
    );
    expect(animated, "Expected a draw-in animation inside no-preference").not.toHaveLength(0);
    for (const { declarations } of animated) {
      const shorthand = list(declarations.get("animation") ?? "");
      const animations = list(declarations.get("animation-name") ?? shorthand.join(","));
      for (const [index, animation] of animations.entries()) {
        expect(animation, "Expected an active draw-in animation").not.toBe("none");
        const duration = valueAt(declarations, "animation-duration", index, shorthand);
        const easing = valueAt(declarations, "animation-timing-function", index, shorthand);
        expect(times(duration)[0], "Expected a positive draw-in duration").toBeGreaterThan(0);
        expect.soft(easing, "Expected the ruled draw-in easing").toMatch(EASING);
      }
    }
    assertDurationCap(figureCss.motion);
  });

  it("eases the trace item's background inside no-preference", () => {
    assertTransition(ruleFor(reportCss.motion, "[data-trace-item]"), "background-color");
    assertDurationCap(reportCss.motion.filter(traceItem));
  });

  it("gives the active trace item the unlayered action-subtle tint", () => {
    const active =
      /^\[data-trace-item\]:has\(\s*\[\s*aria-expanded\s*=\s*(?:"true"|'true'|true)\s*\]\s*\)$/;
    const backgrounds = reportCss.unlayered
      .filter(targets(active))
      .map(({ declarations }) => declarations.get("background-color"));
    expect(backgrounds, "Expected the unlayered expanded trace item tint").toEqual(
      expect.arrayContaining([expect.stringMatching(/^var\(\s*--color-action-subtle\s*\)$/)]),
    );
  });

  it("keeps the transitions and draw-in out of other media and the pinned slot static", () => {
    assertNoMotion(indexCss.outside.filter(details), "transition");
    assertNoMotion(shellCss.outside.filter(overlay), "transition");
    assertNoMotion(shellCss.all.filter(rail), "transition");
    assertNoMotion(figureCss.outside, "animation");
    assertNoMotion(reportCss.outside.filter(traceItem), "transition");
  });
});

const motionDocs = read("../../../docs/design/design-system.md").split(/^## Motion\s*$/m)[1];
const whereCells = motionDocs
  ?.split(/^## /m)[0]
  ?.split(/\r?\n/)
  .filter((line) => line.startsWith("|"))
  .map((line) => line.split("|")[2]?.trim());

it.each(["Expanding section", "Shell rail", "Chart", "Traced paragraph, row or figure"])(
  "documents %s in the Motion table's Where column",
  (where) => {
    expect(whereCells, `Expected the Motion table's Where cell: ${where}`).toContain(where);
  },
);

it("retains the existing Drawer, tabs, accordion Where cell verbatim", () => {
  expect(motionDocs).toContain("| Drawer, tabs, accordion |");
});
